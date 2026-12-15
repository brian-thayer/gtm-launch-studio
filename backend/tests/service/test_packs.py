"""``PackService`` on a migrated database and ``catalog_min``, drafted by the worker on ``MockLLM`` only
(invariant 8): the latest draft of each asset in plan order with its provenance, what the plan asks for that
has no draft (and why), and a read that writes and starts nothing."""

import shutil
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from gtm_studio.adapters.llm import MockLLM
from gtm_studio.catalog.source import FileCatalogSource
from gtm_studio.db.models.audit import AuditEvent
from gtm_studio.db.models.job import Job
from gtm_studio.db.models.llm import LlmCall
from gtm_studio.domain.asset import DRAFT_STATUS
from gtm_studio.domain.clock import utcnow
from gtm_studio.domain.errors import NotFoundError
from gtm_studio.domain.freshness import FreshnessRules
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.pack import FAMILY_NOT_SUPPORTED, NOT_DEFINED, NOT_DRAFTED, TYPE_DROPPED, PackContents
from gtm_studio.domain.solution import Solution
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.context import ContextService
from gtm_studio.services.freshness import FreshnessService
from gtm_studio.services.identity import IdentityService, SeedSummary
from gtm_studio.services.jobs import JobService
from gtm_studio.services.packs import PackService
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.services.solutions import SolutionService
from gtm_studio.settings import Settings
from gtm_studio.worker.runner import run_worker

PMM_ID = "00000000-0000-4000-8000-000000000003"
PLAN = ["brief", "classify", "deep_dive"]  # tier_big: the foundation first, then the core in catalog order


@pytest.fixture
def pmm(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    actor = IdentityService(uow_factory).get_actor(PMM_ID)
    assert actor is not None
    return actor


def _catalog(uow_factory: UnitOfWorkFactory, root: Path) -> CatalogService:
    service = CatalogService(FileCatalogSource(root), uow_factory)
    service.load_initial()
    return service


def _packs(uow_factory: UnitOfWorkFactory, catalog: CatalogService, rules: FreshnessRules) -> PackService:
    context = ContextService(uow_factory, catalog=catalog)
    return PackService(
        uow_factory,
        catalog,
        JobService(uow_factory, catalog, context),
        FreshnessService(uow_factory, catalog, context, rules),
    )


@pytest.fixture
def catalog(uow_factory: UnitOfWorkFactory, catalog_min_dir: Path) -> CatalogService:
    return _catalog(uow_factory, catalog_min_dir)


@pytest.fixture
def packs(
    uow_factory: UnitOfWorkFactory, catalog: CatalogService, freshness_rules: FreshnessRules
) -> PackService:
    return _packs(uow_factory, catalog, freshness_rules)


@pytest.fixture
def draft(
    uow_factory: UnitOfWorkFactory, catalog: CatalogService, pmm: Actor, settings: Settings
) -> Callable[..., Solution]:
    """``draft(["brief"])``: a tier_big solution with a note whose named assets the worker has drafted (every
    planned asset when none are named, ``tier=None`` for no tier and no drafts)."""

    def make(asset_keys: list[str] | None = None, *, tier_key: str | None = "tier_big") -> Solution:
        context = ContextService(uow_factory, catalog=catalog)
        solutions = SolutionService(uow_factory, catalog)
        solution = solutions.create(pmm, "Recording pause")
        context.add_note(pmm, solution.id, "Agents can pause a call recording.", "What changes")
        if tier_key is None:
            return solution
        solution = solutions.set_tier(pmm, solution.id, tier_key)
        jobs = JobService(uow_factory, catalog, context).enqueue_generation(pmm, solution.id, asset_keys)
        for _ in jobs:
            run_worker(settings, llm_client=MockLLM(), once=True)
        return solution

    return make


def _count(engine: Engine, table: type) -> int:
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(table)) or 0


def test_every_planned_draft_is_in_the_pack_in_plan_order(
    packs: PackService, draft: Callable[..., Solution]
) -> None:
    solution = draft()
    contents = packs.gather(solution.id)

    assert [a.asset_key for a in contents.assets] == PLAN
    assert contents.missing == ()
    assert (contents.solution_id, contents.solution_name) == (solution.id, "Recording pause")
    assert (contents.tier_key, contents.tier_label) == ("tier_big", "Big")
    assert contents.tier_labels == {"tier_big": "Big", "tier_small": "Small"}
    assert contents.counts_by_status() == {DRAFT_STATUS: 3}
    brief = contents.assets[0]
    assert (brief.name, brief.audience, brief.gate, brief.family) == (
        "Brief",
        "internal",
        "gate_one",
        "generic_doc",
    )
    assert brief.formats == ("md", "html", "docx", "pdf") and brief.primary_format == "md"
    assert brief.tier_label == "Big" and brief.version.version == 1 and brief.status == DRAFT_STATUS


def test_each_draft_carries_the_model_and_prompt_hash_of_its_call(
    packs: PackService, draft: Callable[..., Solution], migrated_engine: Engine
) -> None:
    contents = packs.gather(draft(["brief"]).id)
    asset = contents.assets[0]

    assert asset.version.llm_call_id is not None
    with Session(migrated_engine) as session:
        call = session.get(LlmCall, asset.version.llm_call_id)
    assert call is not None
    assert (asset.model, asset.prompt_hash) == (call.model, call.prompt_hash) == ("mock", call.prompt_hash)
    assert len(call.prompt_hash) == 64


def test_a_planned_asset_with_no_draft_is_listed_with_the_reason(
    packs: PackService, draft: Callable[..., Solution]
) -> None:
    contents = packs.gather(draft(["brief"]).id)

    assert [a.asset_key for a in contents.assets] == ["brief"]
    assert [(m.asset_key, m.name, m.audience, m.gate, m.reason) for m in contents.missing] == [
        ("classify", "Classify", "internal", "gate_one", NOT_DRAFTED),
        ("deep_dive", "Deep dive", "internal", "gate_two", NOT_DRAFTED),
    ]


def test_with_no_tier_only_the_tier_recommendation_is_planned(
    packs: PackService, draft: Callable[..., Solution]
) -> None:
    contents = packs.gather(draft(tier_key=None).id)

    assert contents.assets == () and contents.tier_key is None and contents.tier_label is None
    assert [m.asset_key for m in contents.missing] == ["classify"]


def test_the_latest_version_of_an_asset_is_the_one_in_the_pack(
    uow_factory: UnitOfWorkFactory,
    catalog: CatalogService,
    packs: PackService,
    draft: Callable[..., Solution],
    pmm: Actor,
    settings: Settings,
) -> None:
    solution = draft(["brief"])
    JobService(uow_factory, catalog, ContextService(uow_factory, catalog=catalog)).enqueue_generation(
        pmm, solution.id, ["brief"], regenerate=True
    )
    run_worker(settings, llm_client=MockLLM(), once=True)

    contents = packs.gather(solution.id)

    assert [(a.asset_key, a.version.version) for a in contents.assets] == [("brief", 2)]


def test_a_draft_carries_the_aha_ids_the_solution_had_when_it_was_written(
    uow_factory: UnitOfWorkFactory,
    catalog: CatalogService,
    packs: PackService,
    draft: Callable[..., Solution],
    pmm: Actor,
    settings: Settings,
) -> None:
    unlinked = draft(["brief"])
    with uow_factory() as uow:
        uow.solutions.set_aha_ids(unlinked.id, "7100000000000000001", "SOL-1", at=datetime.now(UTC))
    JobService(uow_factory, catalog, ContextService(uow_factory, catalog=catalog)).enqueue_generation(
        pmm, unlinked.id, ["brief"], regenerate=True
    )
    run_worker(settings, llm_client=MockLLM(), once=True)

    with uow_factory() as uow:
        versions = {v.version: v for v in uow.assets.list_versions(unlinked.id)}

    # The first draft was written before the link and keeps saying so; the redraft names the Aha! solution.
    assert (versions[1].aha_solution_id, versions[1].aha_reference) == (None, None)
    assert (versions[2].aha_solution_id, versions[2].aha_reference) == ("7100000000000000001", "SOL-1")
    (latest,) = packs.gather(unlinked.id).assets
    assert latest.version.aha_reference == "SOL-1"


def test_a_draft_says_when_the_context_has_changed_since(
    uow_factory: UnitOfWorkFactory,
    catalog: CatalogService,
    packs: PackService,
    draft: Callable[..., Solution],
    pmm: Actor,
) -> None:
    solution = draft(["brief"])
    assert [a.context_changed for a in packs.gather(solution.id).assets] == [False]

    # Measured, not the whole snapshot (S37): a fact the draft did not cite changes nothing ...
    ContextService(uow_factory, catalog=catalog).add_note(pmm, solution.id, "A new fact.", "More")
    assert [a.context_changed for a in packs.gather(solution.id).assets] == [False]

    # ... and a fact it cited does, with its severity beside the flag.
    with uow_factory() as uow:
        source = uow.context.add_source(solution.id, "aha_file", "export.csv", pmm.id, at=utcnow())
        uow.context.add_fact_version(
            solution.id, "note.1", source_id=source.id, label="What changes", value="Agents can pause a call."
        )
    (asset,) = packs.gather(solution.id).assets
    assert (asset.context_changed, asset.freshness.stale, asset.freshness.severity) == (True, True, "minor")


def test_gathering_writes_nothing_and_starts_nothing(
    packs: PackService, draft: Callable[..., Solution], migrated_engine: Engine
) -> None:
    solution = draft(["brief"])
    before = (
        _count(migrated_engine, AuditEvent),
        _count(migrated_engine, Job),
        _count(migrated_engine, LlmCall),
    )

    packs.gather(solution.id)
    packs.gather(solution.id)

    after = (
        _count(migrated_engine, AuditEvent),
        _count(migrated_engine, Job),
        _count(migrated_engine, LlmCall),
    )
    assert before == after


def test_an_unknown_solution_is_not_found(packs: PackService) -> None:
    with pytest.raises(NotFoundError):
        packs.gather("99999999-9999-4999-8999-999999999999")


def _edited_copy(source: Path, tmp_path: Path, edit: Callable[[Path], None]) -> Path:
    copy = tmp_path / "catalog_edited"
    shutil.copytree(source, copy)
    edit(copy)
    return copy


def test_an_asset_the_catalog_cannot_draft_says_why(
    uow_factory: UnitOfWorkFactory,
    catalog_min_dir: Path,
    tmp_path: Path,
    pmm: Actor,
    settings: Settings,
    freshness_rules: FreshnessRules,
) -> None:
    """``deep_dive`` has no folder in one catalog and an output family with no schema in another."""

    def drop_folder(root: Path) -> None:
        shutil.rmtree(root / "asset_types" / "deep_dive")

    def unsupported_family(root: Path) -> None:
        spec = root / "asset_types" / "deep_dive" / "spec.yaml"
        spec.write_text(
            spec.read_text(encoding="utf-8").replace("generic_doc", "email_set"), encoding="utf-8"
        )

    cases = (
        ("no_folder", drop_folder, NOT_DEFINED),
        ("other_family", unsupported_family, FAMILY_NOT_SUPPORTED),
    )
    for label, edit, reason in cases:
        catalog = _catalog(uow_factory, _edited_copy(catalog_min_dir, tmp_path / label, edit))
        context = ContextService(uow_factory, catalog=catalog)
        solutions = SolutionService(uow_factory, catalog)
        solution = solutions.set_tier(pmm, solutions.create(pmm, "Recording pause").id, "tier_big")
        context.add_note(pmm, solution.id, "Agents can pause.", "What changes")

        contents = _packs(uow_factory, catalog, freshness_rules).gather(solution.id)

        assert {m.asset_key: m.reason for m in contents.missing}["deep_dive"] == reason


def test_a_draft_whose_asset_type_the_catalog_has_dropped_is_listed_not_packed(
    uow_factory: UnitOfWorkFactory,
    packs: PackService,
    draft: Callable[..., Solution],
    catalog_min_dir: Path,
    tmp_path: Path,
    freshness_rules: FreshnessRules,
) -> None:
    solution = draft()
    assert [a.asset_key for a in packs.gather(solution.id).assets] == PLAN

    def drop_folder(root: Path) -> None:
        shutil.rmtree(root / "asset_types" / "deep_dive")

    later = _packs(
        uow_factory,
        _catalog(uow_factory, _edited_copy(catalog_min_dir, tmp_path, drop_folder)),
        freshness_rules,
    )
    contents = later.gather(solution.id)

    assert [a.asset_key for a in contents.assets] == ["brief", "classify"]
    assert [(m.asset_key, m.name, m.reason) for m in contents.missing] == [
        ("deep_dive", "deep_dive", TYPE_DROPPED)
    ]


def test_a_pack_gathers_the_same_contents_each_time(
    packs: PackService, draft: Callable[..., Solution]
) -> None:
    solution = draft()
    first, second = packs.gather(solution.id), packs.gather(solution.id)

    assert _same(first, second)


def _same(first: PackContents, second: PackContents) -> bool:
    return (first.assets, first.missing, first.catalog_version_hash) == (
        second.assets,
        second.missing,
        second.catalog_version_hash,
    )
