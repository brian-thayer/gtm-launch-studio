"""The ``gtm`` command line."""

import sys
from contextlib import suppress
from functools import partial
from pathlib import Path
from typing import Annotated

import typer

from gtm_studio import __version__
from gtm_studio.adapters.demo import build_demo_seeder, load_demo_story
from gtm_studio.adapters.llm import build_llm_client
from gtm_studio.adapters.llm.prompts import load_writer_policy
from gtm_studio.adapters.llm.routes import load_model_routes
from gtm_studio.api.app import create_app
from gtm_studio.api.openapi import render_openapi
from gtm_studio.audit.logging import configure_logging
from gtm_studio.auth.dev_users import load_dev_users
from gtm_studio.catalog.loader import CatalogLoadError, catalog_present, load_catalog
from gtm_studio.catalog.source import FileCatalogSource, check_catalog
from gtm_studio.catalog.todos import MARKER, count_todos
from gtm_studio.db import migrate
from gtm_studio.db.engine import make_engine, make_session_factory
from gtm_studio.db.uow import SqlUnitOfWork
from gtm_studio.domain.asset import AssetVersionView
from gtm_studio.domain.catalog import Catalog, IssueSummary
from gtm_studio.domain.errors import DomainError
from gtm_studio.domain.identity import SYSTEM_ROLES
from gtm_studio.domain.llm import LLMError
from gtm_studio.render.theme import slide_counter
from gtm_studio.services.catalog import CatalogService, CatalogStartupError
from gtm_studio.services.context import ContextService
from gtm_studio.services.generation import (
    AssetService,
    GenerationResult,
    GenerationService,
    GenerationSettings,
)
from gtm_studio.services.identity import IdentityService, SeedError
from gtm_studio.services.llm import LlmService
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.settings import REPO_ROOT, Settings
from gtm_studio.worker.runner import run_worker

app = typer.Typer(name="gtm", help="GTM Launch Studio.", no_args_is_help=True, add_completion=False)
db_app = typer.Typer(help="Database migrations.", no_args_is_help=True)
app.add_typer(db_app, name="db")
seed_app = typer.Typer(help="Load seed data.", no_args_is_help=True)
app.add_typer(seed_app, name="seed")
catalog_app = typer.Typer(help="The GTM catalog (gtm_catalog/).", no_args_is_help=True)
app.add_typer(catalog_app, name="catalog")
solution_app = typer.Typer(help="Solutions: inspect one, draft an asset (for tuning).", no_args_is_help=True)
app.add_typer(solution_app, name="solution")
bedrock_app = typer.Typer(help="Check the real Claude setup (Amazon Bedrock).", no_args_is_help=True)
app.add_typer(bedrock_app, name="bedrock")


@app.callback()
def main(ctx: typer.Context) -> None:
    """GTM Launch Studio."""
    # Logs go to stderr, so `gtm openapi > file` stays clean. openapi must not depend on the machine, so
    # it doesn't even read the environment.
    configure_logging(Settings.defaults() if ctx.invoked_subcommand == "openapi" else Settings())


@app.command()
def version() -> None:
    """Print the version."""
    typer.echo(__version__)


@app.command()
def openapi() -> None:
    """Print the OpenAPI schema as JSON, without starting a server.

    Pipe it into frontend/openapi.json. The schema never depends on settings, so the app is built from
    the defaults: a stray GTM_* variable or backend/.env can neither change the output nor break it.
    """
    schema = render_openapi(create_app(Settings.defaults()))
    # Write bytes: text mode on Windows would turn every "\n" into "\r\n" and churn the committed file.
    sys.stdout.flush()
    sys.stdout.buffer.write(schema.encode("ascii"))
    sys.stdout.buffer.flush()


@db_app.command("upgrade")
def db_upgrade(
    revision: Annotated[str, typer.Argument(help="Target revision.")] = "head",
) -> None:
    """Create or migrate the database (GTM_DB_URL) up to a revision, by default the latest."""
    settings = Settings()
    migrate.upgrade(settings, revision)
    typer.echo(f"database is at {migrate.current(settings)}")


@db_app.command("current")
def db_current() -> None:
    """Print the database's migration revision, marked (head) when it is the latest."""
    settings = Settings()
    revision = migrate.current(settings)
    if revision is None:
        typer.echo("(not migrated: run `gtm db upgrade`)")
    else:
        typer.echo(f"{revision} (head)" if revision == migrate.head(settings) else revision)


@db_app.command("revision")
def db_revision(
    message: Annotated[str, typer.Option("-m", "--message", help="What the migration does.")],
    autogenerate: Annotated[
        bool, typer.Option("--autogenerate", help="Fill it in from the models' difference to the database.")
    ] = False,
) -> None:
    """Write a new migration file. With --autogenerate, upgrade the database first; review the result."""
    for script in migrate.new_revision(Settings(), message, autogenerate=autogenerate):
        typer.echo(f"created {script.path}")


@seed_app.command("dev-users")
def seed_dev_users(
    path: Annotated[
        Path | None, typer.Option("--path", help="YAML file. Default: config/dev_users.yaml.")
    ] = None,
) -> None:
    """Create the demo users and their roles (idempotent), and deactivate a dev user the file no longer lists.
    The database must be migrated first."""
    settings = Settings()
    if settings.env == "production":
        typer.echo("refusing to seed dev users when GTM_ENV=production", err=True)
        raise typer.Exit(1)
    if migrate.current(settings) != migrate.head(settings):
        typer.echo("the database is not migrated: run `gtm db upgrade` first", err=True)
        raise typer.Exit(1)
    source = path or settings.config_dir / "dev_users.yaml"
    engine = make_engine(settings)
    try:
        uow_factory: UnitOfWorkFactory = partial(SqlUnitOfWork, make_session_factory(engine))
        seeds = load_dev_users(source)
        summary = IdentityService(uow_factory).seed_dev_users(seeds)
    except SeedError as exc:
        typer.echo(f"seeding failed: {exc}", err=True)
        raise typer.Exit(1) from exc
    finally:
        engine.dispose()
    typer.echo(
        f"dev users: {summary.users_created} created, {summary.users_updated} updated, "
        f"{summary.users_unchanged} unchanged; roles: {summary.roles_created} created"
    )
    if summary.users_deactivated:
        typer.echo(f"deactivated {summary.users_deactivated} dev user(s) no longer in {source.name}")
    _warn_about_undeclared_roles(settings.catalog_dir, {role for seed in seeds for role in seed.roles})


def _warn_about_undeclared_roles(catalog_dir: Path, seeded_roles: set[str]) -> None:
    """Tell the person seeding which roles the catalog doesn't declare. They still work as approver roles,
    but no gate names them, so nobody holding only those can approve anything. Never fails the command."""
    if not catalog_present(catalog_dir):
        return
    try:
        catalog = load_catalog(catalog_dir)
    except CatalogLoadError:
        return  # `gtm catalog validate` is where a broken catalog is reported
    declared = {role.key for role in catalog.lifecycle.roles} | SYSTEM_ROLES
    if undeclared := sorted(seeded_roles - declared):
        typer.echo(
            f"warning: the catalog at {catalog_dir} does not declare these seeded roles: "
            f"{', '.join(undeclared)}",
            err=True,
        )


DEMO_EXPORT = REPO_ROOT / "fixtures" / "demo" / "aha" / "aha_launch_v1.xlsx"


@seed_app.command("demo-launch")
def seed_demo_launch(
    draft: Annotated[
        bool,
        typer.Option(
            "--draft",
            help="Also queue the missing drafts for the solutions that get a tier. A worker writes them: "
            "`gtm worker` (MockLLM unless GTM_LLM_PROVIDER says otherwise).",
        ),
    ] = False,
    file: Annotated[
        Path | None,
        typer.Option(
            "--file", help="The Aha! export to import. Default: fixtures/demo/aha/aha_launch_v1.xlsx."
        ),
    ] = None,
) -> None:
    """Seed the demo team launch (idempotent): import the demo export as its importer, add the team to each
    launch and set three tiers (config/demo_launch.yaml). Run `gtm seed dev-users` first.

    It drafts nothing, and calls no model even with --draft, which only queues the jobs. Loading the catalog
    syncs the roles table to it, as the API does at start-up, so use the API's GTM_CATALOG_DIR.
    """
    settings = Settings()
    if settings.env == "production":
        raise _fail("refusing to seed the demo launch when GTM_ENV=production")
    _require_migrated(settings)
    source = file or DEMO_EXPORT
    try:
        data = source.read_bytes()
    except OSError as exc:
        raise _fail(f"can't read {source} ({type(exc).__name__})") from exc
    engine = make_engine(settings)
    try:
        uow_factory: UnitOfWorkFactory = partial(SqlUnitOfWork, make_session_factory(engine))
        catalog = CatalogService(FileCatalogSource(settings.catalog_dir), uow_factory)
        catalog.load_initial()
        if catalog.state != "ok":
            raise _fail(f"no catalog at {settings.catalog_dir}")
        story = load_demo_story(settings.config_dir / "demo_launch.yaml")
        seeded = build_demo_seeder(settings, uow_factory, catalog).seed(story, source.name, data, draft=draft)
    except CatalogStartupError as exc:
        raise _fail(f"{exc}\nrun `gtm catalog validate`") from exc
    except DomainError as exc:
        raise _fail(f"seeding failed: {exc.detail}") from exc
    finally:
        engine.dispose()
    typer.echo(
        f"demo launch: {seeded.launches_created} launches created, {seeded.solutions_imported} solutions in "
        f"{len(seeded.launches)} launches ({', '.join(seeded.launches)}), "
        f"{seeded.rows_skipped} rows skipped, "
        f"{seeded.members_added} team members added, {seeded.tiers_set} tiers set"
    )
    if draft:
        typer.echo(f"queued {seeded.jobs_queued} drafts: run `gtm worker` to write them")
    for warning in seeded.warnings:
        typer.echo(f"warning: {warning}", err=True)


def _table(rows: list[list[str]]) -> list[str]:
    """Rows as indented, column-aligned lines (all rows have the same number of cells)."""
    if not rows:
        return ["  none"]
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    return [
        "  " + "  ".join(cell.ljust(w) for cell, w in zip(row, widths, strict=True)).rstrip() for row in rows
    ]


def _timing_text(catalog: Catalog, tier_key: str) -> str:
    tier = catalog.tier(tier_key)
    parts: list[str] = []
    if tier.timing is not None:
        parts.append(f"anchor {tier.timing.anchor}")
        if tier.timing.plan_start_days is not None:
            parts.append(f"plan start {tier.timing.plan_start_days:+d}d")
        if tier.timing.core_due_days is not None:
            parts.append(f"core due {tier.timing.core_due_days:+d}d")
    text = f"timing: {', '.join(parts)}" if parts else ""
    return "; ".join(p for p in (text, f"optional: {', '.join(tier.optional)}" if tier.optional else "") if p)


def _render_catalog(catalog: Catalog) -> str:
    """The text `gtm catalog show` prints."""
    gates = catalog.gates_in_order()
    tiers = catalog.tiers_by_rank()
    inherits = "each also gets the core assets of the tiers below it" if catalog.tiers.inherits_lower else ""
    matrix = catalog.matrix()
    triggers = [
        [
            t.key,
            t.context_key or "(a person decides)",
            f"-> {', '.join(t.assets)}",
            f"tiers: {', '.join(t.tiers)}" if t.tiers is not None else "every tier",
        ]
        for t in catalog.tiers.triggers
    ]
    undefined = sorted(catalog.undefined_asset_keys())
    lines = [
        f"version {catalog.version_hash}",
        "",
        "gates, in order",
        *_table(
            [
                [
                    str(g.order),
                    g.key,
                    g.label,
                    f"approvers: {', '.join(g.approver_roles)}"
                    + ("  [release gate]" if g.release_gate else ""),
                ]
                for g in gates
            ]
        ),
        "",
        f"tiers, by rank{f' ({inherits})' if inherits else ''}",
        *_table([[str(t.rank), t.key, t.label, _timing_text(catalog, t.key)] for t in tiers]),
        "",
        "core assets by tier and gate",
        *_table(
            [
                ["", *(g.key for g in gates)],
                *([t.key, *(", ".join(matrix[t.key][g.key]) or "-" for g in gates)] for t in tiers),
            ]
        ),
        "",
        "triggers",
        *(_table(triggers) if triggers else ["  none"]),
        "",
        "asset keys with no asset type folder",
        *([f"  {', '.join(undefined)}"] if undefined else ["  none"]),
    ]
    return "\n".join(lines)


@catalog_app.command("show")
def catalog_show(
    path: Annotated[
        Path | None,
        typer.Option(
            "--path", help="Catalog folder, relative to the working directory. Default: GTM_CATALOG_DIR."
        ),
    ] = None,
) -> None:
    """Print a catalog's version hash, gates, tiers, tier x gate matrix, triggers and missing asset types."""
    root = path if path is not None else Settings().catalog_dir
    if not catalog_present(root):
        typer.echo(f"no catalog at {root}", err=True)
        raise typer.Exit(1)
    try:
        catalog = load_catalog(root)
    except CatalogLoadError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    typer.echo(_render_catalog(catalog))


@catalog_app.command("validate")
def catalog_validate(
    path: Annotated[
        Path | None,
        typer.Option(
            "--path", help="Catalog folder, relative to the working directory. Default: GTM_CATALOG_DIR."
        ),
    ] = None,
    strict: Annotated[
        bool, typer.Option("--strict", help="Count warnings as errors (TODO markers stay warnings).")
    ] = False,
) -> None:
    """List every problem in a catalog. Exits 1 when there is an error."""
    root = path if path is not None else Settings().catalog_dir
    if not catalog_present(root):
        typer.echo(f"no catalog at {root}", err=True)
        raise typer.Exit(1)
    todos = count_todos(root)
    catalog, issues = check_catalog(root, strict=strict, todos=todos)
    summary = IssueSummary(
        errors=sum(issue.level == "error" for issue in issues),
        warnings=sum(issue.level == "warning" for issue in issues),
        todo_count=sum(todos.values()) if catalog is not None else 0,
    )
    typer.echo("issues")
    for line in _table([[issue.level, issue.where, issue.message] for issue in issues]):
        typer.echo(line)
    typer.echo("")
    typer.echo(f"{summary.errors} errors, {summary.warnings} warnings, {summary.todo_count} {MARKER}")
    if catalog is not None:
        typer.echo(f"version {catalog.version_hash}")
    if summary.errors:
        raise typer.Exit(1)


@app.command()
def worker(
    once: Annotated[bool, typer.Option("--once", help="Run at most one queued job, then exit.")] = False,
) -> None:
    """Run the job worker: claim queued drafting jobs one at a time and run them.

    Loads the catalog once at start-up (use the API's GTM_CATALOG_DIR) and fails jobs a dead worker left
    running. A Bedrock run needs GTM_LLM_PROVIDER=bedrock and GTM_ALLOW_BEDROCK=1.
    """
    settings = Settings()
    _require_migrated(settings)
    try:
        run_worker(settings, once=once)
    except KeyboardInterrupt:
        typer.echo("worker stopped", err=True)  # stdout is for command output
    except CatalogStartupError as exc:
        raise _fail(f"{exc}\nrun `gtm catalog validate`") from exc
    except LLMError as exc:
        raise _fail(exc.message) from exc
    except DomainError as exc:
        raise _fail(exc.detail) from exc


# ------------------------------------------------------------------ solution
def _fail(message: str) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(1)


def _require_migrated(settings: Settings) -> None:
    if migrate.current(settings) != migrate.head(settings):
        raise _fail("the database is not migrated: run `gtm db upgrade` first")


def _checks_line(version: AssetVersionView) -> str:
    checks = version.checks
    grounding, brand = checks["grounding"], checks["brand"]
    parts = [
        f"grounding {'ok' if grounding['ok'] else 'FAILED'}",
        f"brand {len(brand['hard'])} hard, {len(brand['soft'])} soft",
    ]
    if "tier" in checks:
        parts.append(f"tier {'ok' if checks['tier']['ok'] else 'UNKNOWN'}")
    if "structure" in checks:
        parts.append(f"structure {'ok' if checks['structure']['ok'] else 'FAILED'}")
    return "; ".join(parts)


@solution_app.command("show")
def solution_show(solution_id: Annotated[str, typer.Argument(help="The solution's ID.")]) -> None:
    """Print a solution's name, tier, sources, fact count, current snapshot hash and draft versions."""
    settings = Settings()
    _require_migrated(settings)
    engine = make_engine(settings)
    try:
        uow_factory: UnitOfWorkFactory = partial(SqlUnitOfWork, make_session_factory(engine))
        with uow_factory() as uow:
            solution = uow.solutions.get(solution_id)
        if solution is None:
            raise _fail("no such solution")
        # The catalog brings the shared competitor profile, so the facts and the hash match what `generate`
        # would freeze. A broken or missing catalog only leaves the profile out.
        catalog = CatalogService(FileCatalogSource(settings.catalog_dir), uow_factory)
        with suppress(CatalogStartupError):
            catalog.load_initial()
        context = ContextService(uow_factory, catalog=catalog)
        facts = context.current_facts(solution_id)
        digest = context.current_snapshot_hash(solution_id)
        versions = AssetService(uow_factory).list_versions(solution_id)
    finally:
        engine.dispose()
    sources = sorted({fact.source.id: fact.source for fact in facts}.values(), key=lambda s: s.seq)
    lines = [
        f"solution {solution.id}",
        f"name: {solution.name}",
        f"tier: {solution.tier_key or '(not set)'}",
        "",
        "sources",
        *_table([[str(s.seq), s.kind, s.label] for s in sources]),
        "",
        f"facts: {len(facts)}",
        f"current snapshot hash: {digest}",
        "",
        "drafts",
        *_table(
            [
                [
                    v.asset_type_key,
                    f"v{v.version}",
                    v.created_at.isoformat(timespec="seconds"),
                    _checks_line(v),
                ]
                for v in versions
            ]
        ),
    ]
    typer.echo("\n".join(lines))


def _print_result(result: GenerationResult, *, show_draft: bool) -> None:
    version = result.version
    usage = result.usage
    checks = version.checks
    lines = [
        f"{version.asset_type_key} v{version.version} (draft, not approved)  id {version.id}",
        f"snapshot {version.snapshot_hash[:12]}  catalog {version.catalog_version_hash}  "
        f"tier {version.tier_key or '(none)'}",
        f"model {result.model}: input {usage.input_tokens}, output {usage.output_tokens}, "
        f"cache read {usage.cache_read_tokens}, cache write {usage.cache_write_tokens} tokens",
        f"checks: {_checks_line(version)}; {len(version.manifest)} facts cited",
    ]
    for item in checks["grounding"]["unknown_ids"]:
        lines.append(f"  unknown fact {item['fact_id']} at {item['path']}: {item['claim']}")
    for item in checks["grounding"]["uncited_claims"]:
        lines.append(f"  uncited claim at {item['path']}: {item['claim']}")
    for level in ("hard", "soft"):
        for item in checks["brand"][level]:
            lines.append(f"  brand {level}: {item['matched']!r} -> {item['suggestion']} at {item['path']}")
    if "tier" in checks and not checks["tier"]["ok"]:
        lines.append(f"  tier: {checks['tier']['recommended_tier']!r} is not a tier of the catalog")
    for item in checks.get("structure", {}).get("findings", []):
        lines.append(f"  structure: {item['rule']} at {item['path']}: {item['claim']}")
    if version.missing_inputs:
        lines += ["missing inputs", *(f"  - {question}" for question in version.missing_inputs)]
    if show_draft:
        lines += ["", version.rendered_md.rstrip()]
    typer.echo("\n".join(lines))


@solution_app.command("generate")
def solution_generate(
    solution_id: Annotated[str, typer.Argument(help="The solution's ID.")],
    asset: Annotated[str, typer.Option("--asset", help="The asset type key to draft.")],
    print_draft: Annotated[bool, typer.Option("--print", help="Print the draft's Markdown too.")] = False,
) -> None:
    """Draft one asset from the solution's current facts and store it as a new version.

    Writes as the system (audited with no actor). An asset other than the tier classification needs the
    tier already set through the API. A Bedrock run needs GTM_LLM_PROVIDER=bedrock and GTM_ALLOW_BEDROCK=1.
    Loading the catalog syncs the roles table to it, as the API does at start-up, so use the API's
    GTM_CATALOG_DIR.
    """
    settings = Settings()
    if settings.env == "production":
        raise _fail("refusing to generate from the command line when GTM_ENV=production")
    try:
        client = build_llm_client(settings)
        routes = load_model_routes(settings.models_file)
        policy = load_writer_policy(settings.prompts_dir)
    except LLMError as exc:
        raise _fail(exc.message) from exc
    except DomainError as exc:
        raise _fail(exc.detail) from exc
    _require_migrated(settings)
    engine = make_engine(settings)
    try:
        uow_factory: UnitOfWorkFactory = partial(SqlUnitOfWork, make_session_factory(engine))
        catalog = CatalogService(FileCatalogSource(settings.catalog_dir), uow_factory)
        catalog.load_initial()
        if catalog.state != "ok":
            raise _fail(f"no catalog at {settings.catalog_dir}")
        service = GenerationService(
            uow_factory,
            LlmService(client, uow_factory),
            catalog,
            policy,
            GenerationSettings(
                max_context_chars=settings.max_context_chars,
                route_max_tokens={name: route.max_tokens for name, route in routes.routes.items()},
            ),
            slide_counter=slide_counter(catalog),
        )
        snapshot = ContextService(uow_factory, catalog=catalog).build_snapshot(None, solution_id)
        result = service.generate_asset(None, solution_id, asset, snapshot.snapshot.id)
    except CatalogStartupError as exc:
        raise _fail(f"{exc}\nrun `gtm catalog validate`") from exc
    except DomainError as exc:
        raise _fail(exc.detail) from exc
    except LLMError as exc:
        raise _fail(f"the model call failed: {exc.message}") from exc
    finally:
        engine.dispose()
    _print_result(result, show_draft=print_draft)


# ------------------------------------------------------------------ bedrock
@bedrock_app.command("check")
def bedrock_check(
    call: Annotated[
        bool,
        typer.Option(
            "--call",
            help="Also make ONE tiny real model call on the writer route. It costs a fraction of a cent.",
        ),
    ] = False,
) -> None:
    """Check the real Claude setup: provider, routes file, client, region and AWS sign-in.

    Free: it asks AWS only who you are (`sts get-caller-identity`) and prints the role's name, never the
    account. Set GTM_LLM_PROVIDER=bedrock and GTM_ALLOW_BEDROCK=1 first (and GTM_MODELS_PATH for a private
    routes file), and run `aws sso login`. Exit 0 when every check passes, 1 otherwise, saying which setting
    to change.
    """
    # Imported here: it loads the AWS and Anthropic SDKs, which no other command needs.
    from gtm_studio.adapters.llm.preflight import run_preflight

    report = run_preflight(Settings(), call=call)
    for check in report.checks:
        typer.echo(f"{'PASS' if check.ok else 'FAIL'}  {check.name}: {check.detail}")
    if not report.ok:
        raise typer.Exit(1)
    typer.echo(
        "Every check passed, and one real call was made."
        if report.called
        else "Every check passed. No model call was made: add --call to make one tiny real call."
    )
