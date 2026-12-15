"""The batch reads and the new tables that freshness stands on (S37): ``current_facts_many`` (and its profile
overlay), ``snapshot_facts_many``, ``removals``, ``latest_keeps`` and the deferral repository, on a migrated
database. The rules under test: a batch read returns exactly what the one-solution read does, with who
supplied each value; the review state ignores a keep; and a deferral is append-only and numbered per
version."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from gtm_studio.adapters.llm import MockLLM
from gtm_studio.catalog.source import FileCatalogSource
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.review import Decision, ReviewState
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.context import ContextService
from gtm_studio.services.identity import IdentityService, SeedSummary
from gtm_studio.services.jobs import JobService
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.services.solutions import SolutionService
from gtm_studio.settings import Settings
from gtm_studio.worker.runner import run_worker

PMM_ID = "00000000-0000-4000-8000-000000000003"
PRODUCT_ID = "00000000-0000-4000-8000-000000000004"
T0 = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)


@pytest.fixture
def settings(settings: Settings, profile_catalog_dir: Path) -> Settings:
    return settings.model_copy(update={"catalog_dir": profile_catalog_dir})


@pytest.fixture
def pmm(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    actor = IdentityService(uow_factory).get_actor(PMM_ID)
    assert actor is not None
    return actor


@pytest.fixture
def catalog(uow_factory: UnitOfWorkFactory, profile_catalog_dir: Path) -> CatalogService:
    service = CatalogService(FileCatalogSource(profile_catalog_dir), uow_factory)
    service.load_initial()
    assert service.state == "ok"
    return service


@pytest.fixture
def context(uow_factory: UnitOfWorkFactory, catalog: CatalogService) -> ContextService:
    return ContextService(uow_factory, catalog=catalog)


def _solution(
    uow_factory: UnitOfWorkFactory, catalog: CatalogService, context: ContextService, pmm: Actor, name: str
) -> str:
    solution = SolutionService(uow_factory, catalog).create(pmm, name)
    context.add_note(pmm, solution.id, f"{name} lets agents pause.", "What changes")
    return solution.id


# ----------------------------------------------------------------------------- current_facts_many
def test_the_batch_read_equals_the_one_solution_read_and_carries_who_supplied_each_value(
    uow_factory: UnitOfWorkFactory, catalog: CatalogService, context: ContextService, pmm: Actor
) -> None:
    ids = [_solution(uow_factory, catalog, context, pmm, name) for name in ("One", "Two", "Three")]

    with uow_factory() as uow:
        many = uow.context.current_facts_many(ids)
        singly = {sid: uow.context.current_facts(sid) for sid in ids}

    assert set(many) == set(ids)
    for sid in ids:
        assert [(f.keypath, f.value_hash, f.version) for f in many[sid]] == [
            (f.keypath, f.value_hash, f.version) for f in singly[sid]
        ]
        (fact,) = many[sid]
        assert fact.source.created_by_user_id == PMM_ID
        assert fact.source.import_id is None  # a note has no import
        assert fact.created_at is not None and fact.version_id


def test_a_solution_with_no_facts_is_absent_and_an_empty_request_reads_nothing(
    uow_factory: UnitOfWorkFactory, catalog: CatalogService, pmm: Actor
) -> None:
    empty = SolutionService(uow_factory, catalog).create(pmm, "Empty").id

    with uow_factory() as uow:
        assert uow.context.current_facts_many([empty]) == {}
        assert uow.context.current_facts_many([]) == {}
        assert uow.context.snapshot_facts_many([]) == {}


def test_the_batch_read_leaves_out_a_retired_fact_and_a_removed_source(
    uow_factory: UnitOfWorkFactory, catalog: CatalogService, context: ContextService, pmm: Actor
) -> None:
    sid = _solution(uow_factory, catalog, context, pmm, "One")
    second = context.add_note(pmm, sid, "A second thing.", "Second")
    with uow_factory() as uow:
        source = uow.context.add_source(sid, "aha_file", "export.csv", PMM_ID, at=T0)
        uow.context.add_fact_version(sid, "aha.x", source_id=source.id, label="X", value="x")
        uow.context.retire_fact(sid, "aha.x", source_id=source.id)
    context.remove_source(pmm, sid, second.source.id)

    with uow_factory() as uow:
        assert [f.keypath for f in uow.context.current_facts_many([sid])[sid]] == ["note.1"]


# ---------------------------------------------------------------------- the profile overlay
def test_the_service_batch_read_adds_the_profile_exactly_as_the_single_read_does(
    uow_factory: UnitOfWorkFactory, catalog: CatalogService, context: ContextService, pmm: Actor
) -> None:
    """``tier_big`` plans ``deep_dive``, which asks for ``facts.audience``, so its solutions see the profile;
    ``tier_small`` plans nothing that does."""
    big = _solution(uow_factory, catalog, context, pmm, "Big")
    small = _solution(uow_factory, catalog, context, pmm, "Small")
    solutions = SolutionService(uow_factory, catalog)
    solutions.set_tier(pmm, big, "tier_big")
    solutions.set_tier(pmm, small, "tier_small")

    many = context.current_facts_many([big, small, "no-such-solution"])

    assert set(many) == {big, small}  # an unknown solution is left out
    for sid in (big, small):
        assert [(f.keypath, f.value_hash) for f in many[sid]] == [
            (f.keypath, f.value_hash) for f in context.current_facts(sid)
        ]
    assert [f.keypath for f in many[big] if f.keypath.startswith("competitor.")] == [
        "competitor.acme.strengths",
        "competitor.acme.summary",
        "competitor.beta.summary",
    ]
    assert not [f for f in many[small] if f.keypath.startswith("competitor.")]
    overlay = next(f for f in many[big] if f.keypath == "competitor.acme.summary")
    assert (overlay.version, overlay.version_id) == (0, "")  # not stored: nobody supplied it
    assert overlay.source.created_by_user_id is None


# ------------------------------------------------------------------------ snapshot_facts_many
def test_a_snapshot_keeps_what_it_froze_and_the_batch_read_gives_it_back_by_id(
    uow_factory: UnitOfWorkFactory, catalog: CatalogService, context: ContextService, pmm: Actor
) -> None:
    sid = _solution(uow_factory, catalog, context, pmm, "One")
    first = context.build_snapshot(pmm, sid).snapshot
    with uow_factory() as uow:
        source = uow.context.add_source(sid, "aha_file", "export.csv", PMM_ID, at=T0)
        uow.context.add_fact_version(
            sid, "note.1", source_id=source.id, label="What changes", value="Changed."
        )
    second = context.build_snapshot(pmm, sid).snapshot

    with uow_factory() as uow:
        found = uow.context.snapshot_facts_many([first.id, second.id, "no-such-snapshot"])

    assert set(found) == {first.id, second.id}
    assert [f.value for f in found[first.id]] == ["One lets agents pause."]
    assert [f.value for f in found[second.id]] == ["Changed."]


# ------------------------------------------------------------------------------------ removals
def test_removals_say_how_a_fact_left_and_who_did_it(
    uow_factory: UnitOfWorkFactory, catalog: CatalogService, context: ContextService, pmm: Actor
) -> None:
    sid = _solution(uow_factory, catalog, context, pmm, "One")
    extra = context.add_note(pmm, sid, "Another.", "Another")
    with uow_factory() as uow:
        source = uow.context.add_source(sid, "aha_file", "export.csv", PRODUCT_ID, at=T0, import_id=None)
        uow.context.add_fact_version(sid, "aha.x", source_id=source.id, label="X", value="x")
        uow.context.retire_fact(sid, "aha.x", source_id=source.id)
    context.remove_source(pmm, sid, extra.source.id)

    with uow_factory() as uow:
        found = uow.context.removals([sid], ["aha.x", "note.2", "note.1"])

    assert set(found) == {(sid, "aha.x"), (sid, "note.2")}  # note.1 is still current
    assert found[(sid, "aha.x")].origin.user_id == PRODUCT_ID  # the tombstone's source
    assert found[(sid, "note.2")].origin.user_id == PMM_ID  # who removed the last source
    assert found[(sid, "note.2")].origin.at is not None
    with uow_factory() as uow:
        assert uow.context.removals([sid], []) == {} and uow.context.removals([], ["aha.x"]) == {}


# ---------------------------------------------------------------------------- reviews and keeps
def _version(
    uow_factory: UnitOfWorkFactory,
    catalog: CatalogService,
    context: ContextService,
    settings: Settings,
    pmm: Actor,
    name: str = "Reviewed",
) -> str:
    """A drafted ``brief`` (the worker ran on ``MockLLM``): only the review tables are under test."""
    solutions = SolutionService(uow_factory, catalog)
    solution = solutions.create(pmm, name)
    context.add_note(pmm, solution.id, f"{name} lets agents pause.", "What changes")
    solutions.set_tier(pmm, solution.id, "tier_big")
    JobService(uow_factory, catalog, context).enqueue_generation(pmm, solution.id, ["brief"])
    run_worker(settings, llm_client=MockLLM(), once=True)
    with uow_factory() as uow:
        return uow.assets.latest_versions([solution.id])[(solution.id, "brief")].version_id


def test_a_keep_is_stored_with_its_baseline_and_never_counts_as_the_review_state(
    uow_factory: UnitOfWorkFactory,
    catalog: CatalogService,
    context: ContextService,
    settings: Settings,
    pmm: Actor,
) -> None:
    version_id = _version(uow_factory, catalog, context, settings, pmm)
    with uow_factory() as uow:
        version = uow.assets.get_version(version_id)
        assert version is not None
        snapshot = uow.context.create_snapshot(version.solution_id, "hash-2", [])
        approved = uow.reviews.add(version_id, Decision.APPROVE, "", PMM_ID, at=T0)
        kept = uow.reviews.add(
            version_id,
            Decision.KEEP_CURRENT,
            "Wording only.",
            PRODUCT_ID,
            at=T0 + timedelta(seconds=1),
            baseline_snapshot_id=snapshot.id,
            baseline_tier_key="tier_small",
        )

    with uow_factory() as uow:
        latest = uow.reviews.latest_by_version([version_id])[version_id]
        keeps = uow.reviews.latest_keeps([version_id, "no-such-version"])

    assert (approved.seq, kept.seq) == (1, 2)  # one numbering for every decision on the version
    assert (latest.id, latest.state) == (approved.id, ReviewState.APPROVED)  # the keep is not a state
    assert set(keeps) == {version_id}
    assert (keeps[version_id].baseline_snapshot_id, keeps[version_id].baseline_tier_key) == (
        snapshot.id,
        "tier_small",
    )


# ------------------------------------------------------------------------------- deferrals
def test_deferrals_are_numbered_per_version_and_the_latest_one_wins(
    uow_factory: UnitOfWorkFactory,
    catalog: CatalogService,
    context: ContextService,
    settings: Settings,
    pmm: Actor,
) -> None:
    one = _version(uow_factory, catalog, context, settings, pmm, "One")
    other = _version(uow_factory, catalog, context, settings, pmm, "Other")
    with uow_factory() as uow:
        first = uow.deferrals.add(one, "fp-1", "Later.", PMM_ID, at=T0)
        second = uow.deferrals.add(one, "fp-2", "", PRODUCT_ID, at=T0 + timedelta(seconds=1))
        elsewhere = uow.deferrals.add(other, "fp-9", "", PMM_ID, at=T0)

    with uow_factory() as uow:
        latest = uow.deferrals.latest_by_version([one, other, "no-such-version"])
        history = uow.deferrals.history(one)
        assert uow.deferrals.latest_by_version([]) == {}

    assert (first.seq, second.seq, elsewhere.seq) == (1, 2, 1)
    assert {vid: d.fingerprint for vid, d in latest.items()} == {one: "fp-2", other: "fp-9"}
    assert [(d.seq, d.reason, d.deferred_by_user_id) for d in history] == [
        (1, "Later.", PMM_ID),
        (2, "", PRODUCT_ID),
    ]
