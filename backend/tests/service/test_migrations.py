import shutil
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import JSON, Boolean, Engine, Integer, String, Text, insert, inspect, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

import gtm_studio.db.models  # noqa: F401  (registers every table on Base.metadata)
from gtm_studio.db import migrate
from gtm_studio.db.base import Base, UTCDateTime
from gtm_studio.db.engine import make_engine
from gtm_studio.db.models.aha import AhaImport, AhaImportSolution, AhaUpload
from gtm_studio.db.models.app_meta import INSTALL_ID_KEY, AppMeta
from gtm_studio.db.models.asset import Asset, AssetVersion
from gtm_studio.db.models.identity import User
from gtm_studio.db.models.launch import Launch, LaunchAlias, LaunchMember
from gtm_studio.db.models.llm import LlmCall
from gtm_studio.db.models.solution import (
    ContextSnapshot,
    ContextSource,
    Solution,
)
from gtm_studio.db.models.solution import SolutionOptionalAsset as OptionalAsset
from gtm_studio.domain.clock import utcnow
from gtm_studio.settings import Settings

SRC = Path(__file__).resolve().parents[2] / "src"


def _tables(engine: Engine) -> set[str]:
    return set(inspect(engine).get_table_names())


def _solution_before_launches(session: Session, user_id: str) -> str:
    """Write a solution row the way the schema had it before ``0012_launches`` (no ``launch_id`` column).
    The ORM model always writes ``launch_id`` and the Aha! columns now, so an old-schema test can't use it.
    Returns the ID."""
    solution_id = str(uuid.uuid4())
    now = utcnow()
    session.execute(
        insert(Solution).values(
            id=solution_id, name="S", created_by_user_id=user_id, created_at=now, updated_at=now
        )
    )
    return solution_id


def _note_with_one_fact(session: Session, solution_id: str, user_id: str) -> tuple[str, str, str]:
    """A note source with one fact and one version, by plain SQL: the ORM rows also write columns added after
    0009 (``import_id``, ``retired``). Returns the source, fact and version IDs."""
    source_id, fact_id, version_id = (str(uuid.uuid4()) for _ in range(3))
    at = "2026-01-01 00:00:00"  # a string: sqlite3's own datetime adapter is deprecated
    session.execute(
        text(
            "INSERT INTO context_sources (id, solution_id, seq, kind, label, created_by_user_id, created_at)"
            " VALUES (:id, :solution, 1, 'note', 'N', :user, :at)"
        ),
        {"id": source_id, "solution": solution_id, "user": user_id, "at": at},
    )
    session.execute(
        text("INSERT INTO facts (id, solution_id, keypath, created_at) VALUES (:id, :s, 'note.1', :at)"),
        {"id": fact_id, "s": solution_id, "at": at},
    )
    session.execute(
        text(
            "INSERT INTO fact_versions (id, fact_id, version, source_id, label, value, value_hash, "
            "confirmed, created_at) VALUES (:id, :fact, 1, :source, 'N', 'v', 'h', 1, :at)"
        ),
        {"id": version_id, "fact": fact_id, "source": source_id, "at": at},
    )
    return source_id, fact_id, version_id


@pytest.fixture
def migrated_engine(settings: Settings) -> Iterator[Engine]:
    """Overrides conftest's copy of the template database: these tests are about Alembic, so they run it."""
    migrate.upgrade(settings)
    engine = make_engine(settings)
    try:
        yield engine
    finally:
        engine.dispose()


def test_a_fresh_database_is_not_migrated_and_asking_does_not_create_it(
    settings: Settings, tmp_path: Path
) -> None:
    assert migrate.current(settings) is None
    assert not (tmp_path / "gtm_studio.db").exists()


def test_upgrade_creates_app_meta_with_an_install_id(settings: Settings, migrated_engine: Engine) -> None:
    assert migrate.current(settings) == "0017_worker_heartbeats" == migrate.head(settings)
    assert {
        "app_meta",
        "alembic_version",
        "llm_calls",
        "aha_uploads",
        "assets",
        "asset_versions",
        "jobs",
        "solution_optional_assets",
        "launches",
        "launch_members",
        "launch_aliases",
        "worker_heartbeats",
    } <= _tables(migrated_engine)
    with Session(migrated_engine) as session:
        install_id = session.scalars(select(AppMeta.value).where(AppMeta.key == INSTALL_ID_KEY)).one()
    assert uuid.UUID(install_id).version == 4


def test_a_database_at_0016_upgrades_to_0017_and_gains_an_empty_worker_table(settings: Settings) -> None:
    migrate.upgrade(settings, "0016_freshness_actions")
    engine = make_engine(settings)
    try:
        assert "worker_heartbeats" not in _tables(engine)

        migrate.upgrade(settings)

        assert migrate.current(settings) == "0017_worker_heartbeats"
        assert "worker_heartbeats" in _tables(engine)
        with engine.connect() as connection:
            assert connection.execute(text("SELECT count(*) FROM worker_heartbeats")).scalar() == 0
        columns = {column["name"] for column in inspect(engine).get_columns("worker_heartbeats")}
        assert {"worker_id", "started_at", "last_seen_at", "provider", "model_label"} <= columns
        # One row per worker process: a second row for the same worker is refused.
        insert = (
            "INSERT INTO worker_heartbeats (id, worker_id, started_at, last_seen_at, provider, created_at, "
            "updated_at) VALUES (:id, 'w-1', '2026-12-18 09:00:00', '2026-12-18 09:00:00', 'mock', "
            "'2026-12-18 09:00:00', '2026-12-18 09:00:00')"
        )
        with engine.begin() as connection:
            connection.execute(text(insert), {"id": "row-1"})
        with engine.begin() as connection, pytest.raises(DBAPIError):
            connection.execute(text(insert), {"id": "row-2"})
    finally:
        engine.dispose()


def test_upgrade_is_idempotent_and_keeps_the_install_id(settings: Settings, migrated_engine: Engine) -> None:
    def install_id() -> str:
        with Session(migrated_engine) as session:
            return session.scalars(select(AppMeta.value).where(AppMeta.key == INSTALL_ID_KEY)).one()

    first = install_id()
    migrate.upgrade(settings)
    assert install_id() == first


def test_upgrade_then_downgrade_then_upgrade(settings: Settings, migrated_engine: Engine) -> None:
    migrate.downgrade(settings, "base")
    assert migrate.current(settings) is None
    assert "app_meta" not in _tables(migrated_engine)
    migrate.upgrade(settings)
    assert migrate.current(settings) == migrate.head(settings)
    assert "app_meta" in _tables(migrated_engine)


def test_a_database_at_0003_upgrades_to_0004_and_stays_append_only(settings: Settings) -> None:
    migrate.upgrade(settings, "0003_audit_events")
    engine = make_engine(settings)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO audit_events (id, occurred_at, actor_display, action, entity_type, "
                    "entity_id, details) VALUES ('e1', '2026-01-01 00:00:00', 'x', 'thing.changed', "
                    "'thing', 't-1', '{}')"
                )
            )
        migrate.upgrade(settings, "0004_audit_pagination_index")
        assert migrate.current(settings) == "0004_audit_pagination_index"
        indexes = {ix["name"]: ix["column_names"] for ix in inspect(engine).get_indexes("audit_events")}
        assert indexes["ix_audit_events_occurred_at_id"] == ["occurred_at", "id"]
        assert "ix_audit_events_occurred_at" not in indexes
        for statement in ("UPDATE audit_events SET action = 'x'", "DELETE FROM audit_events"):
            with engine.begin() as connection, pytest.raises(DBAPIError, match="append-only"):
                connection.execute(text(statement))
        with engine.connect() as connection:
            assert connection.execute(text("SELECT action FROM audit_events")).scalars().all() == [
                "thing.changed"
            ]
    finally:
        engine.dispose()


def test_a_database_at_0008_with_drafts_upgrades_to_0009_and_keeps_every_row(settings: Settings) -> None:
    """The jobs foreign key rebuilds ``llm_calls``, which ``asset_versions`` references. With foreign keys on,
    SQLite refuses to drop it (the S05 follow-up), so ``env.py`` turns them off for the migration and checks
    afterwards."""
    migrate.upgrade(settings, "0008_assets")
    engine = make_engine(settings)
    try:
        with Session(engine) as session:
            user = User(email="a@example.test", display_name="A", auth_provider="dev")
            session.add(user)
            session.flush()
            solution_id = _solution_before_launches(session, user.id)
            snapshot = ContextSnapshot(solution_id=solution_id, content_hash="h" * 64)
            call = LlmCall(
                purpose="p",
                route="writer",
                model="m",
                status="ok",
                input_tokens=1,
                output_tokens=1,
                cache_read_tokens=0,
                cache_write_tokens=0,
                latency_ms=1,
                prompt_hash="p" * 64,
            )
            asset = Asset(solution_id=solution_id, asset_type_key="brief")
            session.add_all([snapshot, call, asset])
            session.flush()
            session.execute(  # a core insert: the ORM row also writes the Aha! columns (0013)
                insert(AssetVersion).values(
                    asset_id=asset.id,
                    version=1,
                    snapshot_id=snapshot.id,
                    snapshot_hash=snapshot.content_hash,
                    catalog_version_hash="c" * 12,
                    content={},
                    rendered_md="# x",
                    manifest=[],
                    checks={},
                    missing_inputs=[],
                    llm_call_id=call.id,
                )
            )
            session.commit()
            call_id = call.id

        migrate.upgrade(settings)

        assert migrate.current(settings) == migrate.head(settings)
        with engine.connect() as connection:
            assert connection.execute(text("SELECT id FROM llm_calls")).scalars().all() == [call_id]
            assert connection.execute(text("SELECT llm_call_id FROM asset_versions")).scalars().all() == [
                call_id
            ]
            assert connection.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        targets = {fk["referred_table"] for fk in inspect(engine).get_foreign_keys("llm_calls")}
        assert targets == {"users", "jobs"}
        assert {ix["name"] for ix in inspect(engine).get_indexes("llm_calls")} == {"ix_llm_calls_created_at"}
    finally:
        engine.dispose()


def test_a_database_at_0009_with_facts_upgrades_to_0010_and_stores_a_system_source(
    settings: Settings,
) -> None:
    """``created_by_user_id`` becomes nullable (the system made a competitor profile source).
    ``fact_versions`` references ``context_sources``, so the rebuild needs foreign keys off (``env.py``):
    no row may be lost."""
    migrate.upgrade(settings, "0009_jobs")
    engine = make_engine(settings)
    try:
        with Session(engine) as session:
            user = User(email="a@example.test", display_name="A", auth_provider="dev")
            session.add(user)
            session.flush()
            solution_id = _solution_before_launches(session, user.id)
            source_id, _fact_id, _version_id = _note_with_one_fact(session, solution_id, user.id)
            session.commit()

        migrate.upgrade(settings)

        assert migrate.current(settings) == migrate.head(settings)
        columns = {c["name"]: c for c in inspect(engine).get_columns("context_sources")}
        assert columns["created_by_user_id"]["nullable"] is True
        with engine.connect() as connection:
            assert connection.execute(text("SELECT id FROM context_sources")).scalars().all() == [source_id]
            assert connection.execute(text("SELECT source_id FROM fact_versions")).scalars().all() == [
                source_id
            ]
            assert connection.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        with Session(engine) as session:
            session.add(
                ContextSource(solution_id=solution_id, seq=2, kind="profile", label="Competitor profile")
            )
            session.commit()
            assert session.scalars(
                select(ContextSource.created_by_user_id).where(ContextSource.seq == 2)
            ).all() == [None]
    finally:
        engine.dispose()


def test_a_database_at_0010_upgrades_to_0011_with_an_empty_optional_assets_table(settings: Settings) -> None:
    """``solution_optional_assets`` is new (S32b): a database that holds a solution keeps it, and the new
    table allows one row per solution and asset."""
    migrate.upgrade(settings, "0010_profile_source")
    engine = make_engine(settings)
    try:
        with Session(engine) as session:
            user = User(email="a@example.test", display_name="A", auth_provider="dev")
            session.add(user)
            session.flush()
            solution_id = _solution_before_launches(session, user.id)
            session.commit()
            user_id = user.id

        migrate.upgrade(settings, "0011_optional_assets")

        assert migrate.current(settings) == "0011_optional_assets"
        with engine.connect() as connection:
            assert connection.execute(text("SELECT id FROM solutions")).scalars().all() == [solution_id]
            assert connection.execute(text("SELECT count(*) FROM solution_optional_assets")).scalar() == 0
            assert connection.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        with Session(engine) as session:
            session.add(
                OptionalAsset(
                    solution_id=solution_id, asset_key="extra_note", opted_in=True, set_by_user_id=user_id
                )
            )
            session.commit()
            session.add(
                OptionalAsset(
                    solution_id=solution_id, asset_key="extra_note", opted_in=False, set_by_user_id=user_id
                )
            )
            with pytest.raises(IntegrityError):  # one row per solution and asset
                session.commit()
    finally:
        engine.dispose()


def test_a_database_at_0011_upgrades_to_0012_and_its_solutions_stay_in_no_launch(settings: Settings) -> None:
    """``solutions`` gains ``launch_id`` (S16b). Most tables reference ``solutions``, so the copy-and-rename
    needs foreign keys off (``env.py``): no row may be lost, an existing solution is in no launch (open, as
    before), and an alias value can be used by one launch only."""
    migrate.upgrade(settings, "0011_optional_assets")
    engine = make_engine(settings)
    try:
        with Session(engine) as session:
            user = User(email="a@example.test", display_name="A", auth_provider="dev")
            session.add(user)
            session.flush()
            solution_id = _solution_before_launches(session, user.id)
            session.add(Asset(solution_id=solution_id, asset_type_key="brief"))
            session.commit()
            user_id = user.id

        migrate.upgrade(settings)

        assert migrate.current(settings) == "0017_worker_heartbeats"
        with engine.connect() as connection:
            assert connection.execute(text("SELECT count(*) FROM solutions")).scalar() == 1  # (0013 keeps it)
            assert connection.execute(text("SELECT id, launch_id FROM solutions")).all() == [
                (solution_id, None)
            ]
            assert connection.execute(text("SELECT count(*) FROM assets")).scalar() == 1
            assert connection.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        assert {ix["name"] for ix in inspect(engine).get_indexes("solutions")} >= {"ix_solutions_launch_id"}
        targets = {fk["referred_table"] for fk in inspect(engine).get_foreign_keys("solutions")}
        assert targets == {"users", "launches"}
        with Session(engine) as session:
            now = utcnow()
            launch = Launch(name="R1.2027", created_by_user_id=user_id)
            other = Launch(name="R2.2027", created_by_user_id=user_id)
            session.add_all([launch, other])
            session.flush()
            session.add(LaunchMember(launch_id=launch.id, user_id=user_id, role="owner", created_at=now))
            session.add(
                LaunchAlias(
                    launch_id=launch.id, aha_value="Wave 5", normalized="wave 5", created_by_user_id=user_id
                )
            )
            session.commit()
            session.add(
                LaunchAlias(
                    launch_id=other.id, aha_value="WAVE 5", normalized="wave 5", created_by_user_id=user_id
                )
            )
            with pytest.raises(IntegrityError):  # one normalised value belongs to one launch
                session.commit()
            session.rollback()
            session.add(LaunchMember(launch_id=launch.id, user_id=user_id, role="member", created_at=now))
            with pytest.raises(IntegrityError):  # a person is a member of a launch once
                session.commit()
    finally:
        engine.dispose()


def test_a_database_at_0012_upgrades_to_0013_and_its_solutions_have_no_aha_ids(settings: Settings) -> None:
    """``solutions`` gains two unique, nullable Aha! identifiers and ``asset_versions`` two plain ones (S17b).
    A copy-and-rename of a table everything references must lose no row, and a solution made by hand (NULL
    identifiers) is allowed any number of times while a real identifier belongs to one solution only."""
    migrate.upgrade(settings, "0012_launches")
    engine = make_engine(settings)
    try:
        with Session(engine) as session:
            user = User(email="a@example.test", display_name="A", auth_provider="dev")
            session.add(user)
            session.flush()
            solution_id = _solution_before_launches(session, user.id)
            session.commit()
            user_id = user.id

        migrate.upgrade(settings)

        assert migrate.current(settings) == "0017_worker_heartbeats"
        with engine.connect() as connection:
            assert connection.execute(
                text("SELECT id, aha_solution_id, aha_reference FROM solutions")
            ).all() == [(solution_id, None, None)]
            assert connection.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        version_columns = {column["name"] for column in inspect(engine).get_columns("asset_versions")}
        assert {"aha_solution_id", "aha_reference"} <= version_columns
        with Session(engine) as session:
            session.add_all(
                [Solution(name=f"By hand {n}", created_by_user_id=user_id) for n in range(2)]
            )  # NULL identifiers repeat freely
            session.add(
                Solution(name="A", created_by_user_id=user_id, aha_solution_id="1", aha_reference="X-1")
            )
            session.commit()
            session.add(
                Solution(name="B", created_by_user_id=user_id, aha_solution_id="1", aha_reference="X-2")
            )
            with pytest.raises(IntegrityError):  # one Aha! Solution ID is one solution
                session.commit()
            session.rollback()
            session.add(
                Solution(name="C", created_by_user_id=user_id, aha_solution_id="2", aha_reference="X-1")
            )
            with pytest.raises(IntegrityError):  # and so is one reference #
                session.commit()
    finally:
        engine.dispose()


def test_a_database_at_0013_upgrades_to_0014_and_its_facts_are_not_retired(settings: Settings) -> None:
    """``context_sources`` gains a nullable ``import_id`` and ``fact_versions`` a ``retired`` flag (S17c).
    Both tables are referenced by others, so each copy-and-rename needs foreign keys off (``env.py``): no row
    may be lost, an existing fact version is not a tombstone, an existing source belongs to no import, and an
    import records a solution once."""
    migrate.upgrade(settings, "0013_solution_aha_ids")
    engine = make_engine(settings)
    try:
        with Session(engine) as session:
            user = User(email="a@example.test", display_name="A", auth_provider="dev")
            session.add(user)
            session.flush()
            solution_id = _solution_before_launches(session, user.id)
            source_id, _fact_id, version_id = _note_with_one_fact(session, solution_id, user.id)
            session.commit()
            user_id = user.id

        migrate.upgrade(settings)

        assert migrate.current(settings) == "0017_worker_heartbeats"
        with engine.connect() as connection:
            assert connection.execute(text("SELECT id, import_id FROM context_sources")).all() == [
                (source_id, None)
            ]
            assert connection.execute(
                text("SELECT id, retired, replaces_version FROM fact_versions")
            ).all() == [(version_id, 0, None)]
            assert connection.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        assert {"aha_imports", "aha_import_solutions"} <= _tables(engine)
        with Session(engine) as session:
            upload = AhaUpload(blob_key="ab/cd/x.csv", filename="x.csv", size=1, uploaded_by_user_id=user_id)
            session.add(upload)
            session.flush()
            record = AhaImport(upload_id=upload.id, sheet="CSV", imported_by_user_id=user_id, at=utcnow())
            session.add(record)
            session.flush()
            session.add(AhaImportSolution(import_id=record.id, solution_id=solution_id, outcome="created"))
            session.commit()
            session.add(AhaImportSolution(import_id=record.id, solution_id=solution_id, outcome="updated"))
            with pytest.raises(IntegrityError):  # one row per solution and import
                session.commit()
    finally:
        engine.dispose()


def test_a_database_at_0015_upgrades_to_0016_and_its_reviews_stay_append_only(settings: Settings) -> None:
    """``asset_reviews`` gains a keep's baseline snapshot and tier (a batch copy that drops the append-only
    triggers, which the migration puts back), and ``asset_deferrals`` is new and append-only too (S37). A
    review written before keeps existed is untouched, and a state decision's baseline is empty."""
    migrate.upgrade(settings, "0015_asset_reviews")
    engine = make_engine(settings)
    try:
        with Session(engine) as session:
            user = User(email="a@example.test", display_name="A", auth_provider="dev")
            session.add(user)
            session.flush()
            solution_id = _solution_before_launches(session, user.id)
            snapshot = ContextSnapshot(solution_id=solution_id, content_hash="h")
            asset = Asset(solution_id=solution_id, asset_type_key="brief")
            session.add_all([snapshot, asset])
            session.flush()
            version = AssetVersion(
                asset_id=asset.id,
                version=1,
                snapshot_id=snapshot.id,
                snapshot_hash="h",
                catalog_version_hash="c",
                content={},
                rendered_md="",
                manifest=[],
                checks={},
                missing_inputs=[],
            )
            session.add(version)
            session.flush()
            session.execute(
                text(
                    "INSERT INTO asset_reviews (id, asset_version_id, seq, decision, comment,"
                    " reviewer_user_id, at)"
                    " VALUES ('r1', :version, 1, 'approve', '', :user, '2026-12-15 10:00:00')"
                ),
                {"version": version.id, "user": user.id},
            )
            session.commit()
            version_id, user_id, snapshot_id = version.id, user.id, snapshot.id

        migrate.upgrade(settings)

        assert migrate.current(settings) == "0017_worker_heartbeats"
        with engine.connect() as connection:
            assert connection.execute(
                text("SELECT id, decision, baseline_snapshot_id, baseline_tier_key FROM asset_reviews")
            ).all() == [("r1", "approve", None, None)]
            assert connection.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        assert "asset_deferrals" in _tables(engine)
        for table, row in (("asset_reviews", "r1"), ("asset_deferrals", None)):
            if row is None:
                with engine.begin() as connection:
                    connection.execute(
                        text(
                            "INSERT INTO asset_deferrals (id, asset_version_id, seq, fingerprint, reason,"
                            " deferred_by_user_id, at)"
                            " VALUES ('d1', :v, 1, 'f', '', :u, '2026-12-15 10:00:00')"
                        ),
                        {"v": version_id, "u": user_id},
                    )
                row = "d1"
            with engine.begin() as connection, pytest.raises(DBAPIError, match="append-only"):
                connection.execute(  # the names are this test's own constants
                    text(f"UPDATE {table} SET id = id || 'x' WHERE id = '{row}'")  # noqa: S608
                )
            with engine.begin() as connection, pytest.raises(DBAPIError, match="append-only"):
                connection.execute(text(f"DELETE FROM {table} WHERE id = '{row}'"))  # noqa: S608
        with engine.begin() as connection:  # a keep can name the snapshot it accepted
            connection.execute(
                text(
                    "INSERT INTO asset_reviews (id, asset_version_id, seq, decision, comment,"
                    " reviewer_user_id, at, baseline_snapshot_id, baseline_tier_key)"
                    " VALUES ('r2', :v, 2, 'keep_current', 'ok', :u, '2026-12-15 11:00:00', :s, 'tier_big')"
                ),
                {"v": version_id, "u": user_id, "s": snapshot_id},
            )
    finally:
        engine.dispose()


def test_llm_calls_is_indexed_by_time_and_has_no_unbounded_text_column(migrated_engine: Engine) -> None:
    """The cost log keeps token counts and a hash: a ``Text`` column could hold a prompt."""
    inspector = inspect(migrated_engine)
    indexes = {ix["name"]: ix["column_names"] for ix in inspector.get_indexes("llm_calls")}
    assert indexes == {"ix_llm_calls_created_at": ["created_at"]}
    assert [c["name"] for c in inspector.get_columns("llm_calls") if isinstance(c["type"], Text)] == []


def test_the_solution_tables_enforce_the_identities_the_context_model_relies_on(
    migrated_engine: Engine,
) -> None:
    """A source number, a fact's keypath, a fact's version and a snapshot's content are each unique."""
    inspector = inspect(migrated_engine)
    unique = {
        table: {tuple(c["column_names"]) for c in inspector.get_unique_constraints(table)}
        for table in ("context_sources", "facts", "fact_versions", "context_snapshots")
    }
    assert unique == {
        "context_sources": {("solution_id", "seq")},
        "facts": {("solution_id", "keypath")},
        "fact_versions": {("fact_id", "version")},
        "context_snapshots": {("solution_id", "content_hash")},
    }
    assert {"solutions", "snapshot_facts"} <= _tables(migrated_engine)


def test_models_and_migrations_agree(migrated_engine: Engine) -> None:
    """A failure means a model changed without a migration: `gtm db revision -m "..." --autogenerate`."""
    with migrated_engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        assert compare_metadata(context, Base.metadata) == []


def test_autogenerate_writes_a_self_contained_migration(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`gtm db revision --autogenerate` end to end, in a copy of the migrations folder with no
    versions, so every model table is new and the generated code covers every column type."""
    scripts = tmp_path / "migrations"
    shutil.copytree(migrate.MIGRATIONS_DIR, scripts, ignore=shutil.ignore_patterns("versions", "__pycache__"))
    (scripts / "versions").mkdir()
    monkeypatch.setattr(migrate, "MIGRATIONS_DIR", scripts)

    [script] = migrate.new_revision(settings, "every table", autogenerate=True)

    code = Path(script.path).read_text(encoding="utf-8")
    assert "op.create_table('app_meta'" in code
    assert "sa.DateTime(timezone=True)" in code
    assert "UTCDateTime" not in code  # migrations must not depend on application code
    assert "gtm_studio" not in code


def test_models_use_portable_column_types_only() -> None:
    """Types that behave the same on SQLite and Postgres. Timestamps must be UTCDateTime, not DateTime."""
    portable = (String, Text, JSON, Boolean, Integer, UTCDateTime)
    offenders = [
        f"{table.name}.{column.name}: {column.type!r}"
        for table in Base.metadata.tables.values()
        for column in table.columns
        if not isinstance(column.type, portable)
    ]
    assert offenders == []


def test_the_schema_is_only_ever_created_by_migrations() -> None:
    offenders = [str(p.relative_to(SRC)) for p in SRC.rglob("*.py") if "create_all" in p.read_text("utf-8")]
    assert offenders == []
