"""``gtm solution show`` and ``gtm solution generate`` against a seeded solution, on ``MockLLM`` and the real
catalog. ``generate`` refuses production, and refuses Bedrock without the allow flag."""

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session
from typer.testing import CliRunner

from gtm_studio.adapters.llm import BEDROCK_DISABLED
from gtm_studio.catalog.loader import load_catalog
from gtm_studio.catalog.source import FileCatalogSource
from gtm_studio.cli import app
from gtm_studio.db.models.asset import AssetVersion as AssetVersionRow
from gtm_studio.domain.audit import AuditFilters
from gtm_studio.domain.solution import Solution
from gtm_studio.services.activity import ActivityService
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.context import ContextService
from gtm_studio.services.identity import IdentityService, SeedSummary
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.services.solutions import SolutionService
from gtm_studio.settings import REPO_ROOT, Settings

runner = CliRunner()
REAL_DIR = REPO_ROOT / "gtm_catalog"
REAL = load_catalog(REAL_DIR)
_DECIDER = REAL.tier_decider()
assert _DECIDER is not None
DECIDER_KEY = _DECIDER.spec.key
SMALLEST = REAL.tiers_by_rank()[-1].key
GENERIC = next(
    key for key in REAL.core_assets(SMALLEST) if REAL.asset_types[key].spec.family == "generic_doc"
)
PMM_ID = "00000000-0000-4000-8000-000000000003"
PRODUCT_ID = "00000000-0000-4000-8000-000000000004"  # only the product role sets a tier in the real catalog


@pytest.fixture(autouse=True)
def _point_the_cli_at_the_test_database(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GTM_ENV", "test")
    monkeypatch.setenv("GTM_DB_URL", settings.db_url)
    monkeypatch.setenv("GTM_CATALOG_DIR", str(REAL_DIR))
    monkeypatch.setenv("GTM_STORAGE_DIR", str(settings.storage_dir))


def _solution(uow_factory: UnitOfWorkFactory, *, tier: str | None) -> Solution:
    actor = IdentityService(uow_factory).get_actor(PMM_ID)
    assert actor is not None
    catalog = CatalogService(FileCatalogSource(REAL_DIR), uow_factory)
    catalog.load_initial()
    solutions = SolutionService(uow_factory, catalog)
    solution = solutions.create(actor, "Recording pause")
    ContextService(uow_factory).add_note(
        actor, solution.id, "Agents can pause a call recording.", "What changes"
    )
    if not tier:
        return solution
    decider = IdentityService(uow_factory).get_actor(PRODUCT_ID)
    assert decider is not None
    return solutions.set_tier(decider, solution.id, tier)


def test_generate_drafts_stores_and_prints_then_show_lists_it(
    uow_factory: UnitOfWorkFactory, seeded: SeedSummary, db_session: Session
) -> None:
    solution = _solution(uow_factory, tier=SMALLEST)

    result = runner.invoke(app, ["solution", "generate", solution.id, "--asset", GENERIC, "--print"])

    assert result.exit_code == 0, result.output
    assert f"{GENERIC} v1 (draft, not approved)" in result.output
    assert "model mock: input " in result.output
    assert "grounding ok" in result.output
    assert "\n# " in result.output  # the draft's Markdown, because of --print
    assert db_session.scalar(select(func.count()).select_from(AssetVersionRow)) == 1
    events = ActivityService(uow_factory).list_events(AuditFilters(action_prefix="asset."), limit=10).items
    assert [(e.action, e.actor_user_id, e.actor_display) for e in events] == [
        ("asset.draft_generated", None, "system")
    ]

    shown = runner.invoke(app, ["solution", "show", solution.id])
    assert shown.exit_code == 0, shown.output
    for part in ("name: Recording pause", f"tier: {SMALLEST}", "facts: 1", "current snapshot hash: ", "note"):
        assert part in shown.output
    assert f"{GENERIC}  v1" in shown.output


def _core_tier(asset_key: str) -> str:
    return next(t.key for t in REAL.tiers_by_rank() if asset_key in REAL.core_assets(t.key))


def test_generate_prints_a_deck_with_its_structure_check(
    uow_factory: UnitOfWorkFactory, seeded: SeedSummary
) -> None:
    """S34b: the deck family drafts with MockLLM. Its one slide has the first layout, `title`, which may
    hold just a name, so the two-word title is not flagged (the rule itself is in test_checks.py)."""
    solution = _solution(uow_factory, tier=_core_tier("pitch_deck"))
    result = runner.invoke(app, ["solution", "generate", solution.id, "--asset", "pitch_deck", "--print"])
    assert result.exit_code == 0, result.output
    assert "pitch_deck v1 (draft, not approved)" in result.output
    assert "grounding ok" in result.output and "structure ok" in result.output
    assert "\n## Slide 1: " in result.output and "> **Speaker notes:** " in result.output


def test_generate_prints_a_battlecard_that_cites_the_competitor_profile(
    uow_factory: UnitOfWorkFactory, seeded: SeedSummary, db_session: Session
) -> None:
    """S34b: the CLI's snapshot holds the shared competitor profile (S13c), and MockLLM cites the first
    facts in the prompt, the note and then a profile fact, so every comparison has a competitor fact."""
    solution = _solution(uow_factory, tier=_core_tier("battlecard"))
    result = runner.invoke(app, ["solution", "generate", solution.id, "--asset", "battlecard", "--print"])
    assert result.exit_code == 0, result.output
    assert "grounding ok" in result.output and "structure ok" in result.output
    assert "\n## Where we differ\n" in result.output
    manifest = db_session.scalars(select(AssetVersionRow.manifest)).one()
    assert any(fact_id.startswith("F:competitor.") for fact_id, _ in manifest)


def test_generate_without_print_leaves_the_draft_out(
    uow_factory: UnitOfWorkFactory, seeded: SeedSummary
) -> None:
    solution = _solution(uow_factory, tier=None)
    result = runner.invoke(app, ["solution", "generate", solution.id, "--asset", DECIDER_KEY])
    assert result.exit_code == 0, result.output
    assert "tier UNKNOWN" in result.output  # the mock's recommended tier is not a catalog key
    assert "\n# " not in result.output


def test_generate_reports_a_missing_tier_without_a_traceback(
    uow_factory: UnitOfWorkFactory, seeded: SeedSummary
) -> None:
    solution = _solution(uow_factory, tier=None)
    result = runner.invoke(app, ["solution", "generate", solution.id, "--asset", GENERIC])
    assert result.exit_code == 1
    assert "needs a confirmed tier" in result.output
    assert "Traceback" not in result.output


def test_show_and_generate_report_an_unknown_solution(migrated_engine: Engine) -> None:
    assert runner.invoke(app, ["solution", "show", "nope"]).exit_code == 1
    result = runner.invoke(app, ["solution", "generate", "nope", "--asset", GENERIC])
    assert result.exit_code == 1
    assert "no such solution" in result.output


@pytest.mark.usefixtures("hosted_env")
def test_generate_refuses_production(migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GTM_ENV", "production")
    result = runner.invoke(app, ["solution", "generate", "any", "--asset", GENERIC])
    assert result.exit_code == 1
    assert "production" in result.output


def test_generate_refuses_bedrock_without_the_allow_flag(
    migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GTM_LLM_PROVIDER", "bedrock")
    result = runner.invoke(app, ["solution", "generate", "any", "--asset", GENERIC])
    assert result.exit_code == 1
    assert BEDROCK_DISABLED in result.output


def test_show_needs_a_migrated_database() -> None:
    result = runner.invoke(app, ["solution", "show", "any"])
    assert result.exit_code == 1
    assert "gtm db upgrade" in result.output
