"""The shared competitor profile in a solution's context (S13c, ADR-0009), on a migrated database and the
``profile_catalog_dir`` catalog (``deep_dive``, core at ``tier_big`` only, needs the context key the profile
feeds).

``MockLLM`` only (invariant 8). A read shows the profile's facts without writing; building a snapshot stores
them in a ``profile`` source; editing the profile is changed context, a hint that starts nothing."""

from collections.abc import Callable
from pathlib import Path

import pytest

from gtm_studio.adapters.llm import MockLLM
from gtm_studio.adapters.llm.prompts import load_writer_policy
from gtm_studio.catalog.source import FileCatalogSource
from gtm_studio.domain.audit import AuditAction, AuditEventView, AuditFilters
from gtm_studio.domain.drafting import Claim, GenericDraft, Section
from gtm_studio.domain.errors import ConflictError, InvalidInputError
from gtm_studio.domain.freshness import FreshnessRules
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.solution import PROFILE_SOURCE_ID, Solution
from gtm_studio.services.activity import ActivityService
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.context import ContextService
from gtm_studio.services.drafts import DraftService
from gtm_studio.services.freshness import FreshnessService
from gtm_studio.services.generation import GenerationService, GenerationSettings
from gtm_studio.services.identity import IdentityService, SeedSummary
from gtm_studio.services.jobs import JobService
from gtm_studio.services.llm import LlmService
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.services.solutions import SolutionService
from gtm_studio.settings import REPO_ROOT

PMM_ID = "00000000-0000-4000-8000-000000000003"
PROFILE_IDS = [  # by keypath: the order a stored source's facts come back in
    "F:competitor.acme.strengths",
    "F:competitor.acme.summary",
    "F:competitor.beta.summary",
]


# ------------------------------------------------------------------ fixtures
@pytest.fixture
def pmm(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    actor = IdentityService(uow_factory).get_actor(PMM_ID)
    assert actor is not None
    return actor


@pytest.fixture
def root(profile_catalog_dir: Path) -> Path:
    """``catalog_min`` with the profile of ``tests/conftest.py``: Acme and Beta."""
    return profile_catalog_dir


@pytest.fixture
def catalog(uow_factory: UnitOfWorkFactory, root: Path) -> CatalogService:
    service = CatalogService(FileCatalogSource(root), uow_factory)
    service.load_initial()
    assert service.state == "ok"
    return service


@pytest.fixture
def context(uow_factory: UnitOfWorkFactory, catalog: CatalogService) -> ContextService:
    return ContextService(uow_factory, catalog=catalog)


@pytest.fixture
def make_solution(
    uow_factory: UnitOfWorkFactory, catalog: CatalogService, context: ContextService, pmm: Actor
) -> Callable[..., Solution]:
    def make(tier_key: str | None = "tier_big", *, note: bool = True) -> Solution:
        solutions = SolutionService(uow_factory, catalog)
        solution = solutions.create(pmm, "Recording pause")
        if note:
            context.add_note(pmm, solution.id, "Agents can pause a recording.", "What changes")
        if tier_key is not None:
            solution = solutions.set_tier(pmm, solution.id, tier_key)
        return solution

    return make


def _edit_profile(root: Path, old: str, new: str) -> None:
    path = root / "competitors.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")


def _events(uow_factory: UnitOfWorkFactory, solution: Solution, action: AuditAction) -> list[AuditEventView]:
    filters = AuditFilters(entity_type="solution", entity_id=solution.id, action_prefix=action.value)
    return ActivityService(uow_factory).list_events(filters, limit=100).items


# ------------------------------------------------- when the profile is in a snapshot
def test_a_snapshot_holds_the_profiles_facts_with_stable_ids_when_the_plan_needs_them(
    make_solution: Callable[..., Solution], context: ContextService, uow_factory: UnitOfWorkFactory
) -> None:
    solution = make_solution("tier_big")

    snapshot = context.build_snapshot(None, solution.id)

    ids = [fact.id for fact in snapshot.facts]
    # The note's source came first. A snapshot orders by source seq, so a note added after the first sync
    # would follow the profile here, although `current_facts` always lists the people's facts first.
    assert ids == ["F:note.1", *PROFILE_IDS]
    profile = [fact for fact in snapshot.facts if fact.source.kind == "profile"]
    assert {fact.source.label for fact in profile} == {"Competitor profile"}
    assert {fact.context_key for fact in profile} == {"facts.audience"}
    assert profile[0].value == "- Fast\n- Cheap\n\nSource: Analyst report (2026-11-02)"
    with uow_factory() as uow:  # what the snapshot froze is stored, and is what a later read returns
        assert [f.id for f in uow.context.snapshot_facts(snapshot.snapshot.id)] == ids


def test_a_plan_that_does_not_need_the_profile_gets_nothing(
    make_solution: Callable[..., Solution], context: ContextService, uow_factory: UnitOfWorkFactory
) -> None:
    for tier in ("tier_small", None):
        solution = make_solution(tier)
        snapshot = context.build_snapshot(None, solution.id)

        assert [fact.id for fact in snapshot.facts] == ["F:note.1"]
        assert [fact.id for fact in context.current_facts(solution.id)] == ["F:note.1"]
        assert _events(uow_factory, solution, AuditAction.CONTEXT_PROFILE_SYNCED) == []
        with uow_factory() as uow:
            assert uow.context.find_live_source_by_kind(solution.id, "profile") is None


def test_changing_the_tier_changes_whether_the_profile_applies(
    make_solution: Callable[..., Solution],
    context: ContextService,
    catalog: CatalogService,
    uow_factory: UnitOfWorkFactory,
    pmm: Actor,
) -> None:
    solution = make_solution("tier_big")
    big = context.build_snapshot(pmm, solution.id)
    SolutionService(uow_factory, catalog).set_tier(pmm, solution.id, "tier_small")

    assert [f.id for f in context.current_facts(solution.id)] == ["F:note.1"]  # a stored profile is left out
    small = context.build_snapshot(pmm, solution.id)

    assert [f.id for f in small.facts] == ["F:note.1"]
    assert small.snapshot.id != big.snapshot.id
    assert [f.id for f in big.facts] == ["F:note.1", *PROFILE_IDS]  # the older snapshot keeps its facts


def test_a_read_shows_the_profile_without_writing_and_hashes_like_the_snapshot_will(
    make_solution: Callable[..., Solution], context: ContextService, uow_factory: UnitOfWorkFactory
) -> None:
    solution = make_solution("tier_big")

    facts = context.current_facts(solution.id)
    hash_before = context.current_snapshot_hash(solution.id)

    assert [f.id for f in facts] == ["F:note.1", *PROFILE_IDS]
    assert {f.source.id for f in facts if f.keypath.startswith("competitor.")} == {PROFILE_SOURCE_ID}
    with uow_factory() as uow:  # nothing stored by reading
        assert uow.context.find_live_source_by_kind(solution.id, "profile") is None
    assert _events(uow_factory, solution, AuditAction.CONTEXT_PROFILE_SYNCED) == []
    snapshot = context.build_snapshot(None, solution.id)
    assert snapshot.snapshot.content_hash == hash_before == context.current_snapshot_hash(solution.id)
    assert [f.id for f in context.current_facts(solution.id)] == [f.id for f in snapshot.facts]


def test_the_profile_alone_is_not_context(
    make_solution: Callable[..., Solution],
    context: ContextService,
    catalog: CatalogService,
    uow_factory: UnitOfWorkFactory,
    pmm: Actor,
) -> None:
    """A solution with a tier and no notes would otherwise be drafted from competitor facts alone."""
    solution = make_solution("tier_big", note=False)
    jobs = JobService(uow_factory, catalog, context)

    assert context.has_context(solution.id) is False
    assert len(context.current_facts(solution.id)) == 3
    with pytest.raises(ConflictError, match="no context yet"):
        jobs.enqueue_generation(pmm, solution.id, None)
    with uow_factory() as uow:
        assert uow.jobs.list_for_solution(solution.id) == []
        assert (
            uow.context.find_live_source_by_kind(solution.id, "profile") is None
        )  # a refusal writes nothing

    context.add_note(pmm, solution.id, "Now there is something.")
    assert context.has_context(solution.id) is True
    queued = jobs.enqueue_generation(pmm, solution.id, ["deep_dive"])
    assert len(queued) == 1


# ---------------------------------------------------------------- the stored source
def test_building_again_stores_and_audits_nothing_new(
    make_solution: Callable[..., Solution],
    context: ContextService,
    uow_factory: UnitOfWorkFactory,
    pmm: Actor,
) -> None:
    solution = make_solution("tier_big")
    first = context.build_snapshot(pmm, solution.id)
    second = context.build_snapshot(None, solution.id)

    assert second.snapshot.id == first.snapshot.id
    (event,) = _events(uow_factory, solution, AuditAction.CONTEXT_PROFILE_SYNCED)
    assert event.actor_user_id == pmm.id
    assert event.details["fact_count"] == 3
    assert event.details["replaced_source_id"] is None
    assert "Acme" not in str(event.details)  # IDs, counts and hashes, never the profile's text
    with uow_factory() as uow:
        sources = [f.source for f in uow.context.current_facts(solution.id) if f.source.kind == "profile"]
    assert len({source.id for source in sources}) == 1


def test_the_system_can_build_it_and_the_source_has_no_creator(
    make_solution: Callable[..., Solution], context: ContextService, uow_factory: UnitOfWorkFactory
) -> None:
    solution = make_solution("tier_big")
    context.build_snapshot(None, solution.id)  # `gtm solution generate`

    (event,) = _events(uow_factory, solution, AuditAction.CONTEXT_PROFILE_SYNCED)
    assert (event.actor_user_id, event.actor_display) == (None, "system")
    with uow_factory() as uow:
        source = uow.context.find_live_source_by_kind(solution.id, "profile")
    assert source is not None
    assert (source.created_by_user_id, source.label) == (None, "Competitor profile")


def test_a_failed_audit_event_rolls_the_sync_back(
    make_solution: Callable[..., Solution],
    audit_fails: UnitOfWorkFactory,
    catalog: CatalogService,
    context: ContextService,
    uow_factory: UnitOfWorkFactory,
    pmm: Actor,
) -> None:
    solution = make_solution("tier_big")
    with pytest.raises(RuntimeError, match="audit failed"):
        ContextService(audit_fails, catalog=catalog).build_snapshot(pmm, solution.id)

    with uow_factory() as uow:
        assert uow.context.find_live_source_by_kind(solution.id, "profile") is None
        assert [f.keypath for f in uow.context.current_facts(solution.id)] == ["note.1"]


def test_the_profile_source_cannot_be_removed_by_a_person(
    make_solution: Callable[..., Solution],
    context: ContextService,
    uow_factory: UnitOfWorkFactory,
    pmm: Actor,
) -> None:
    solution = make_solution("tier_big")
    with pytest.raises(InvalidInputError, match=r"edit competitors\.yaml"):
        context.remove_source(pmm, solution.id, PROFILE_SOURCE_ID)  # the id shown before it is stored

    context.build_snapshot(pmm, solution.id)
    with uow_factory() as uow:
        stored = uow.context.find_live_source_by_kind(solution.id, "profile")
    assert stored is not None
    with pytest.raises(InvalidInputError, match=r"edit competitors\.yaml"):
        context.remove_source(pmm, solution.id, stored.id)
    assert len(context.current_facts(solution.id)) == 4


# -------------------------------------------------------------- editing the profile
def test_editing_the_profile_changes_the_hash_and_the_context_and_keeps_the_ids(
    make_solution: Callable[..., Solution],
    context: ContextService,
    catalog: CatalogService,
    root: Path,
    uow_factory: UnitOfWorkFactory,
    pmm: Actor,
) -> None:
    solution = make_solution("tier_big")
    old_catalog_hash = catalog.current.version_hash
    old = context.build_snapshot(pmm, solution.id)
    old_hash = context.current_snapshot_hash(solution.id)

    _edit_profile(root, "Acme sells widgets.", "Acme sells widgets and gizmos.")
    result = catalog.reload(pmm)
    assert result.ok and result.new_hash != result.old_hash

    assert catalog.current.version_hash != old_catalog_hash
    assert context.current_snapshot_hash(solution.id) != old_hash  # changed context, before any new snapshot
    new = context.build_snapshot(pmm, solution.id)
    assert [f.id for f in new.facts] == [f.id for f in old.facts]  # the same IDs: a citation still lands
    changed = {f.id: f.value for f in new.facts}["F:competitor.acme.summary"]
    assert changed.startswith("Acme sells widgets and gizmos.")
    assert {f.id: f.value for f in old.facts}["F:competitor.acme.summary"].startswith("Acme sells widgets.\n")
    (first, second) = _events(uow_factory, solution, AuditAction.CONTEXT_PROFILE_SYNCED)[::-1]
    assert second.details["replaced_source_id"] == first.details["source_id"]


def test_a_competitor_the_profile_drops_leaves_the_solution_but_not_its_old_snapshot(
    make_solution: Callable[..., Solution],
    context: ContextService,
    catalog: CatalogService,
    root: Path,
    pmm: Actor,
) -> None:
    solution = make_solution("tier_big")
    old = context.build_snapshot(pmm, solution.id)

    path = root / "competitors.yaml"
    text = path.read_text(encoding="utf-8")
    path.write_text(text[: text.index("  - key: beta")], encoding="utf-8")
    catalog.reload(pmm)
    new = context.build_snapshot(pmm, solution.id)

    assert [f.id for f in new.facts] == ["F:note.1", *PROFILE_IDS[:2]]
    assert "F:competitor.beta.summary" in [f.id for f in old.facts]
    assert "F:competitor.beta.summary" not in [f.id for f in context.current_facts(solution.id)]


def test_editing_the_profile_marks_a_draft_as_changed_and_queues_nothing(
    make_solution: Callable[..., Solution],
    context: ContextService,
    catalog: CatalogService,
    root: Path,
    uow_factory: UnitOfWorkFactory,
    pmm: Actor,
    freshness_rules: FreshnessRules,
) -> None:
    """The hint is not a trigger (invariant 2): a person regenerates."""
    solution = make_solution("tier_big")
    snapshot = context.build_snapshot(pmm, solution.id)
    llm = MockLLM()
    GenerationService(
        uow_factory,
        LlmService(llm, uow_factory),
        catalog,
        load_writer_policy(REPO_ROOT / "config" / "prompts"),
        GenerationSettings(max_context_chars=120_000, route_max_tokens={"writer": 16_000}),
    ).generate_asset(pmm, solution.id, "deep_dive", snapshot.snapshot.id)
    drafts = DraftService(
        uow_factory, catalog, FreshnessService(uow_factory, catalog, context, freshness_rules)
    )
    (summary,) = drafts.list_assets(solution.id)
    assert summary.latest.context_changed is False

    # The mock writer cites the first two facts of the context: the note and Acme's strengths. Beta's source
    # is a fact the draft never cited, so editing it changes nothing (S37).
    _edit_profile(root, "Customer interview", "Customer call")
    catalog.reload(pmm)
    (summary,) = drafts.list_assets(solution.id)
    assert summary.latest.context_changed is False

    _edit_profile(root, "Analyst report", "Analyst note")
    catalog.reload(pmm)

    (summary,) = drafts.list_assets(solution.id)
    assert summary.latest.context_changed is True
    assert (summary.latest.freshness.severity, summary.latest.freshness.changed_count) == ("minor", 1)
    assert len(llm.calls) == 1
    with uow_factory() as uow:
        assert uow.jobs.list_for_solution(solution.id) == []


# --------------------------------------------------------------- drafting from it
def test_a_draft_cites_profile_facts_that_exist_in_its_snapshot(
    make_solution: Callable[..., Solution],
    context: ContextService,
    catalog: CatalogService,
    uow_factory: UnitOfWorkFactory,
    pmm: Actor,
) -> None:
    solution = make_solution("tier_big")
    snapshot = context.build_snapshot(pmm, solution.id)
    draft = GenericDraft(
        title="Against Acme",
        sections=[
            Section(
                heading="Where they stand",
                claims=[
                    Claim(text="Acme sells widgets.", fact_ids=["F:competitor.acme.summary"]),
                    Claim(text="- Fast\n- Cheap", fact_ids=["F:competitor.acme.strengths", "F:note.1"]),
                ],
            )
        ],
        missing_inputs=[],
    )
    llm = MockLLM([draft])
    service = GenerationService(
        uow_factory,
        LlmService(llm, uow_factory),
        catalog,
        load_writer_policy(REPO_ROOT / "config" / "prompts"),
        GenerationSettings(max_context_chars=120_000, route_max_tokens={"writer": 16_000}),
    )

    version = service.generate_asset(pmm, solution.id, "deep_dive", snapshot.snapshot.id).version

    assert version.checks["grounding"]["ok"] is True
    assert sorted(fact_id for fact_id, _ in version.manifest) == [
        "F:competitor.acme.strengths",
        "F:competitor.acme.summary",
        "F:note.1",
    ]
    hashes = {fact.id: fact.value_hash for fact in snapshot.facts}
    assert all(hashes[fact_id] == value_hash for fact_id, value_hash in version.manifest)
    (request,) = llm.calls
    prompt = "\n".join(block.text for block in request.system_blocks)
    assert "[F:competitor.beta.summary] Beta: Summary: Beta sells gadgets." in prompt
    assert "Source: Customer interview (2026-10-01)" in prompt


def test_mockllm_cites_profile_facts_it_finds_in_the_prompt(
    make_solution: Callable[..., Solution],
    context: ContextService,
    catalog: CatalogService,
    uow_factory: UnitOfWorkFactory,
    pmm: Actor,
) -> None:
    """With no canned answer, ``MockLLM`` cites the first facts of the prompt: the people's, then the
    profile's (a snapshot with only the profile's would cite those)."""
    solution = make_solution("tier_big", note=False)
    solutions = SolutionService(uow_factory, catalog)
    assert solutions.get(solution.id).tier_key == "tier_big"
    snapshot = context.build_snapshot(None, solution.id)  # the CLI can build it with no note at all
    assert [f.id for f in snapshot.facts] == PROFILE_IDS

    service = GenerationService(
        uow_factory,
        LlmService(MockLLM(), uow_factory),
        catalog,
        load_writer_policy(REPO_ROOT / "config" / "prompts"),
        GenerationSettings(max_context_chars=120_000, route_max_tokens={"writer": 16_000}),
    )
    version = service.generate_asset(None, solution.id, "deep_dive", snapshot.snapshot.id).version

    assert version.checks["grounding"]["ok"] is True
    assert {fact_id for fact_id, _ in version.manifest} <= set(PROFILE_IDS)
    assert version.manifest
