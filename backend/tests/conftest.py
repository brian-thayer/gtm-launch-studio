"""Shared fixtures. Tests never read the developer's real backend/.env or GTM_* environment."""

import io
import json
import logging
import os
import re
import shutil
import uuid
from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path
from types import TracebackType
from typing import Any, cast

import pytest
import structlog
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from gtm_studio.adapters.freshness import load_freshness_rules
from gtm_studio.api.app import create_app
from gtm_studio.api.introspection import RouteInfo, list_routes
from gtm_studio.audit.logging import QUIET_LIBRARIES, StderrHandler, configure_logging
from gtm_studio.auth.dev_users import load_dev_users
from gtm_studio.catalog.loader import load_catalog
from gtm_studio.db.engine import make_engine, make_session_factory, sqlite_file
from gtm_studio.db.migrate import upgrade
from gtm_studio.db.uow import SqlUnitOfWork
from gtm_studio.domain.catalog import Catalog
from gtm_studio.domain.freshness import FreshnessRules
from gtm_studio.domain.identity import Actor, UserRecord
from gtm_studio.render import pdf as render_pdf_module
from gtm_studio.services.identity import IdentityService, SeedSummary
from gtm_studio.services.ports import UnitOfWork, UnitOfWorkFactory
from gtm_studio.settings import REPO_ROOT, Settings


def _ignore_the_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in [n for n in os.environ if n.startswith("GTM_")]:
        monkeypatch.delenv(name)
    monkeypatch.setitem(Settings.model_config, "env_file", None)


@pytest.fixture(autouse=True)
def _isolate_settings_from_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep a developer's shell and backend/.env out of every test.

    Removes the GTM_* variables and turns off the .env file at the class level. (Not ``_env_file=None``
    per call: pyright drops pydantic-settings' underscore keyword arguments.)
    """
    _ignore_the_machine(monkeypatch)


_SERVER_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")


@pytest.fixture(autouse=True)
def _restore_logging() -> Iterator[None]:
    """``configure_logging`` (called by app start-up and the CLI) changes process-wide state. Put it back
    after every test, so one test's logging setup never reaches the next."""
    root = logging.getLogger()
    level = root.level
    servers = {
        name: (logging.getLogger(name).handlers[:], logging.getLogger(name).propagate)
        for name in _SERVER_LOGGERS
    }
    library_levels = {name: logging.getLogger(name).level for name in QUIET_LIBRARIES}
    yield
    structlog.reset_defaults()
    root.handlers[:] = [h for h in root.handlers if not isinstance(h, StderrHandler)]
    root.setLevel(level)
    for name, (handlers, propagate) in servers.items():
        logging.getLogger(name).handlers[:] = handlers
        logging.getLogger(name).propagate = propagate
    for name, library_level in library_levels.items():
        logging.getLogger(name).setLevel(library_level)


@pytest.fixture(autouse=True)
def _restore_pdf_gate() -> Iterator[None]:
    """App start-up sets the process's PDF gate from its settings (S40d), and a test may set its own. Put the
    gate back after every test, so a cap of 1 in one test never reaches the next."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(render_pdf_module, "_gate", render_pdf_module._gate)  # pyright: ignore[reportPrivateUsage]
        yield


@pytest.fixture
def stderr_logs(settings: Settings, capsys: pytest.CaptureFixture[str]) -> Callable[[], list[dict[str, Any]]]:
    """Configure logging as the app does (JSON, because ``settings.env`` is ``test``) and return a function
    that gives the JSON log lines written to stderr since it was last called."""
    configure_logging(settings)

    def read() -> list[dict[str, Any]]:
        lines = capsys.readouterr().err.splitlines()
        return [json.loads(line) for line in lines if line.startswith("{")]

    return read


CATALOG_MIN = Path(__file__).parent / "fixtures" / "catalog_min"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Test settings: ``env=test``, no .env file, all storage under tmp_path, and ``catalog_min`` as the
    catalog, so a test doesn't read the real ``gtm_catalog/`` unless it says so (``test_real_catalog.py``)."""
    return Settings(
        env="test",
        db_url=f"sqlite:///{(tmp_path / 'gtm_studio.db').as_posix()}",
        storage_dir=tmp_path / "storage",
        catalog_dir=CATALOG_MIN,
    )


@pytest.fixture
def freshness_rules(settings: Settings) -> FreshnessRules:
    """The real ``config/freshness.yaml``: what the tests mean by "the config defaults" (S37)."""
    return load_freshness_rules(settings.freshness_file)


@pytest.fixture
def no_catalog_settings(settings: Settings, tmp_path: Path) -> Settings:
    """``settings`` with an empty folder as the catalog: the app starts with no catalog loaded."""
    empty = tmp_path / "no_catalog"
    empty.mkdir()
    return settings.model_copy(update={"catalog_dir": empty})


OIDC_ROLE_MAP = """\
group_to_roles:
  pmm-group: [pmm]
  enablement-group: [enablement]
  admins: [admin]
default_roles: [viewer]
"""


@pytest.fixture
def hosted_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """The variables a hosted deployment needs besides GTM_ENV: the OIDC provider, its four values, an
    https frontend and a real session secret. Tests that build ``Settings()`` for production use it."""
    for name, value in {
        "GTM_AUTH_PROVIDER": "oidc",
        "GTM_SESSION_SECRET": "s" * 48,
        "GTM_OIDC_ISSUER": "https://idp.example.test",
        "GTM_OIDC_CLIENT_ID": "gtm-studio",
        "GTM_OIDC_CLIENT_SECRET": "client-secret-value",
        "GTM_OIDC_REDIRECT_URL": "https://gtm.example.test/api/auth/oidc/callback",
        "GTM_FRONTEND_BASE_URL": "https://gtm.example.test",
    }.items():
        monkeypatch.setenv(name, value)


@pytest.fixture
def oidc_settings(settings: Settings, tmp_path: Path) -> Settings:
    """``settings`` with the OIDC provider on and a role map (``OIDC_ROLE_MAP``) written to tmp_path."""
    role_map = tmp_path / "oidc_roles.yaml"
    role_map.write_text(OIDC_ROLE_MAP, encoding="utf-8")
    return Settings(
        env="test",
        db_url=settings.db_url,
        storage_dir=settings.storage_dir,
        catalog_dir=settings.catalog_dir,
        auth_provider="oidc",
        oidc_issuer="https://idp.example.test",
        oidc_client_id="gtm-studio",
        oidc_client_secret=SecretStr("client-secret-value"),
        oidc_redirect_url="http://localhost:5173/api/auth/oidc/callback",
        oidc_role_map_path=role_map,
    )


@pytest.fixture
def api_routes(settings: Settings) -> list[RouteInfo]:
    """Every endpoint of the app. Use it for any test that audits all routes."""
    return list_routes(create_app(settings))


@pytest.fixture(scope="session")
def _migrated_template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One SQLite file migrated to head, once per test run. ``migrated_engine`` hands each test a copy:
    copying a file is far cheaper than running every migration again."""
    template = tmp_path_factory.mktemp("template") / "gtm_studio.db"
    with pytest.MonkeyPatch.context() as monkeypatch:  # session-scoped: the autouse fixture isn't active
        _ignore_the_machine(monkeypatch)
        upgrade(Settings(env="test", db_url=f"sqlite:///{template.as_posix()}"))
    # Alembic disposes its engine, so SQLite has checkpointed the WAL into the file and removed it.
    assert not template.with_name(f"{template.name}-wal").exists()
    return template


@pytest.fixture
def migrated_engine(settings: Settings, _migrated_template: Path) -> Iterator[Engine]:
    """An engine on a fresh database at ``settings.db_url`` (in tmp_path, so one per test), migrated to
    head: a copy of the session's template. Tests of Alembic itself run the migrations instead
    (``tests/service/test_migrations.py`` overrides this fixture)."""
    db_file = sqlite_file(make_url(settings.db_url))
    assert db_file is not None
    shutil.copyfile(_migrated_template, db_file)
    engine = make_engine(settings)
    try:
        yield engine
    finally:
        engine.dispose()  # releases the SQLite file so tmp_path can be cleaned up on Windows


@pytest.fixture
def db_session(migrated_engine: Engine) -> Iterator[Session]:
    """A session on the migrated test database. It does not commit for you."""
    with make_session_factory(migrated_engine)() as session:
        yield session


@pytest.fixture
def client(settings: Settings, migrated_engine: Engine) -> Iterator[TestClient]:
    """A TestClient for an app built from the test settings, on the migrated database. Entering it
    runs the app lifespan."""
    with TestClient(create_app(settings)) as test_client:
        yield test_client


@pytest.fixture
def uow_factory(migrated_engine: Engine) -> UnitOfWorkFactory:
    """Units of work on the migrated test database, as services receive them."""
    return partial(SqlUnitOfWork, make_session_factory(migrated_engine))


class _FailingAudit:
    def record(self, *_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("audit failed")


class _AuditFailsUnitOfWork:
    """A real unit of work whose audit log raises, so a service's change has been made (and flushed) when
    the audit event fails. Whatever the service wrote must roll back with it."""

    def __init__(self, inner: UnitOfWork) -> None:
        self._inner = inner

    def __enter__(self) -> "_AuditFailsUnitOfWork":
        self._inner.__enter__()
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None, /
    ) -> None:
        self._inner.__exit__(exc_type, exc, tb)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    @property
    def audit(self) -> _FailingAudit:
        return _FailingAudit()


@pytest.fixture
def audit_fails(uow_factory: UnitOfWorkFactory) -> UnitOfWorkFactory:
    """Like ``uow_factory`` (the same database), but the audit log raises ``RuntimeError("audit failed")``
    when a service records an event: for tests that a change and its event commit or roll back together."""
    return lambda: cast(UnitOfWork, _AuditFailsUnitOfWork(uow_factory()))


@pytest.fixture
def seeded(uow_factory: UnitOfWorkFactory) -> SeedSummary:
    """The migrated database with the demo users from ``config/dev_users.yaml`` in it."""
    seeds = load_dev_users(REPO_ROOT / "config" / "dev_users.yaml")
    return IdentityService(uow_factory).seed_dev_users(seeds)


AddPerson = Callable[..., Actor]


@pytest.fixture
def add_person(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> AddPerson:
    """``add_person("Casey Colleague", "pmm")``: one more active dev-provider user holding that role, as an
    ``Actor``. ``config/dev_users.yaml`` has one person per working role (ADR-0012, S46f), so a test that
    needs a third approver (someone off a team, a second owner) makes one. Its email is made from the name
    and sorts after the seeded users', so ``login_as(role)`` still finds the seeded person first."""

    def make(name: str, role: str = "pmm") -> Actor:
        slug = re.sub(r"[^a-z0-9]+", ".", name.lower()).strip(".")
        person = UserRecord(
            id=str(uuid.uuid4()),
            email=f"zz.{slug}@example.test",
            display_name=name,
            is_active=True,
            auth_provider="dev",
            auth_subject=None,
            roles=frozenset({role}),
        )
        with uow_factory() as uow:
            uow.identity.ensure_role(role, label=role, source="dev_seed")
            uow.identity.upsert_user(person)
            uow.identity.set_roles(person.id, [role], source="dev_seed")
        return person.to_actor()

    return make


@pytest.fixture
def catalog_min_dir() -> Path:
    """The tiny committed catalog (neutral names). Read it; copy it with ``catalog_min_copy`` to change it."""
    return CATALOG_MIN


@pytest.fixture
def catalog_min_copy(tmp_path: Path) -> Path:
    """A writable copy of ``catalog_min`` in tmp_path, for tests that break or edit a catalog."""
    return Path(shutil.copytree(CATALOG_MIN, tmp_path / "catalog"))


PROFILE_FILE = """fields:
  - { key: summary, label: Summary, context_key: facts.audience }
  - { key: strengths, label: Strengths, context_key: facts.audience }
competitors:
  - key: acme
    name: Acme
    source: Analyst report
    date: 2026-11-02
    values:
      summary: Acme sells widgets.
      strengths: [Fast, Cheap]
  - key: beta
    name: Beta
    source: Customer interview
    date: 2026-10-01
    values:
      summary: Beta sells gadgets.
"""


@pytest.fixture
def profile_catalog_dir(catalog_min_copy: Path) -> Path:
    """A writable copy of ``catalog_min`` with a shared competitor profile (S13c): Acme and Beta, feeding
    ``facts.audience`` (which now accepts ``profile`` as a source). ``deep_dive``, core at ``tier_big`` only,
    needs ``facts.audience``, so ``tier_big`` plans the profile and ``tier_small`` does not."""
    keys = catalog_min_copy / "context_keys.yaml"
    keys.write_text(
        keys.read_text(encoding="utf-8").replace("sources: [note, qa]", "sources: [note, qa, profile]")
    )
    spec = catalog_min_copy / "asset_types" / "deep_dive" / "spec.yaml"
    spec.write_text(
        spec.read_text(encoding="utf-8").replace(
            "required_context: [facts.summary]", "required_context: [facts.summary, facts.audience]"
        )
    )
    (catalog_min_copy / "competitors.yaml").write_text(PROFILE_FILE, encoding="utf-8")
    return catalog_min_copy


@pytest.fixture
def dev_role_catalog_dir(catalog_min_copy: Path) -> Path:
    """A writable copy of ``catalog_min`` whose approver roles are ones the dev users hold (S32c): gate one is
    approved by ``pmm`` and gate two by ``enablement`` (Priya and Peyton), so a test can ask who in a
    launch could approve what. The tier decider (gate one's ``classify``) is approved by ``pmm`` and
    ``enablement``, as in ``catalog_min`` (S36, S46f). A test module uses it by shadowing ``settings`` with
    ``settings.model_copy(update={"catalog_dir": dev_role_catalog_dir})``."""
    lifecycle = catalog_min_copy / "lifecycle.yaml"
    text = lifecycle.read_text(encoding="utf-8")
    for old, new in (
        ("approver_roles: [role_a, role_b]", "approver_roles: [enablement]"),
        ("approver_roles: [role_a]", "approver_roles: [pmm]"),
        ("  - { key: role_a, label: Role A }\n", ""),  # pmm and enablement are declared already
        ("  - { key: role_b, label: Role B }\n", ""),
    ):
        assert old in text, old
        text = text.replace(old, new)
    lifecycle.write_text(text, encoding="utf-8")
    return catalog_min_copy


@pytest.fixture
def catalog_min(catalog_min_dir: Path) -> Catalog:
    """``catalog_min`` loaded."""
    return load_catalog(catalog_min_dir)


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    """An app built from the test settings. Add test-only routes to it before using ``login_as``."""
    return create_app(settings)


@pytest.fixture
def make_docx() -> Callable[..., bytes]:
    """``make_docx([("Heading 1", "Pricing"), ("Normal", "Some text.")], table=[["a", "b"]])``: a real .docx,
    built in memory. Each item is ``(style name, text)``."""

    def build(paragraphs: list[tuple[str, str]], *, table: list[list[str]] | None = None) -> bytes:
        import docx

        document = docx.Document()
        for style, text in paragraphs:
            document.add_paragraph(text, style=style)
        if table:
            grid = document.add_table(rows=len(table), cols=len(table[0]))
            for r, row in enumerate(table):
                for c, cell in enumerate(row):
                    grid.cell(r, c).text = cell
        out = io.BytesIO()
        document.save(out)
        return out.getvalue()

    return build


@pytest.fixture
def make_pdf() -> Callable[..., bytes]:
    """``make_pdf(["page one text", "page two text"], password=None)``: a minimal one-line-per-page PDF with
    a text layer (an empty string gives a page with no text, like a scan). ``password`` encrypts it."""

    def build(pages: list[str], *, password: str | None = None) -> bytes:
        count = len(pages)
        kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(count))
        objects = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            f"<< /Type /Pages /Kids [{kids}] /Count {count} >>".encode(),
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        ]
        for i, text in enumerate(pages):
            objects.append(
                "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * i} 0 R >>".encode()
            )
            escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode()
            objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        out = bytearray(b"%PDF-1.4\n")
        offsets: list[int] = []
        for number, body in enumerate(objects, start=1):
            offsets.append(len(out))
            out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
        xref = len(out)
        out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
        out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
        out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
        if password is None:
            return bytes(out)
        from pypdf import PdfReader, PdfWriter

        writer = PdfWriter(clone_from=PdfReader(io.BytesIO(bytes(out))))
        writer.encrypt(password, algorithm="AES-256")
        encrypted = io.BytesIO()
        writer.write(encrypted)
        return encrypted.getvalue()

    return build


def _fill_cached_values(sheet_xml: bytes, values: list[str]) -> bytes:
    """Put each value into the next empty ``<v></v>``: openpyxl writes a formula cell with no cached value."""
    queue = iter(values)
    return re.sub(rb"<v></v>", lambda _match: f"<v>{next(queue)}</v>".encode(), sheet_xml)


@pytest.fixture
def make_xlsx() -> Callable[..., bytes]:
    """``make_xlsx({"Sheet": [["Name", "Total"], ["a", {"formula": "1+1", "cached": 2}]]})``: a real .xlsx,
    built in memory. A string is always stored as text (even ``=1+1``); a ``{"formula", "cached"}`` dict is
    a formula cell with the value Excel would have cached (openpyxl writes none, so it is patched in)."""

    def build(sheets: dict[str, list[list[Any]]]) -> bytes:
        import zipfile

        import openpyxl

        book = openpyxl.Workbook()
        book.remove(book.active)  # type: ignore[arg-type]
        cached: list[list[str]] = []
        for title, rows in sheets.items():
            sheet = book.create_sheet(title)
            values: list[str] = []
            for row in rows:
                sheet.append([None if isinstance(v, dict) else v for v in row])
                for column, value in enumerate(row, start=1):
                    cell = sheet.cell(sheet.max_row, column)
                    if isinstance(value, dict):
                        cell.value = f"={value['formula']}"
                        values.append(str(value["cached"]))
                    elif isinstance(value, str):
                        cell.data_type = "s"
            cached.append(values)
        raw = io.BytesIO()
        book.save(raw)
        patched = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(raw.getvalue())) as source, zipfile.ZipFile(patched, "w") as target:
            for item in source.infolist():
                content = source.read(item.filename)
                match = re.fullmatch(r"xl/worksheets/sheet(\d+)\.xml", item.filename)
                if match:
                    content = _fill_cached_values(content, cached[int(match.group(1)) - 1])
                target.writestr(item, content)
        return patched.getvalue()

    return build


LoginAs = Callable[..., TestClient]


@pytest.fixture
def login_as(app: FastAPI, seeded: SeedSummary) -> Iterator[LoginAs]:
    """``login_as("pmm")``: a TestClient signed in as the first seeded user holding that role (or, with
    ``user_id=``, as that user: a person ``add_person`` made). Each call gets its own cookie jar, so one test
    can act as several people. Pass ``csrf=False`` to leave out the ``X-Requested-With`` header on every
    request after the login."""
    with TestClient(app):  # runs the lifespan once, for every client below

        def _login_as(role_key: str = "", *, csrf: bool = True, user_id: str | None = None) -> TestClient:
            http = TestClient(app)
            header = {"X-Requested-With": "gtm-studio"}
            users = http.get("/api/auth/options").json()["dev_users"]
            user = next(u for u in users if (u["id"] == user_id if user_id else role_key in u["roles"]))
            response = http.post("/api/auth/dev/login", json={"user_id": user["id"]}, headers=header)
            assert response.status_code == 200, response.text
            if csrf:
                http.headers.update(header)
            return http

        yield _login_as
