"""``GenerationService`` on a migrated database and the **real** catalog, with ``MockLLM`` only (invariant 8):
every defined asset type drafts at every tier it applies to, versions are append-only, and the checks and the
audit event say what they should."""

import json
from collections.abc import Callable

import pytest
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from gtm_studio.adapters.llm import MockLLM
from gtm_studio.adapters.llm.prompts import load_writer_policy
from gtm_studio.catalog.families import KNOWN_FAMILIES
from gtm_studio.catalog.loader import load_catalog
from gtm_studio.catalog.source import FileCatalogSource
from gtm_studio.db.models.asset import AssetVersion as AssetVersionRow
from gtm_studio.db.models.llm import LlmCall
from gtm_studio.domain.audit import AuditAction, AuditFilters
from gtm_studio.domain.drafting import (
    FAMILIES,
    BattlecardDraft,
    Claim,
    Comparison,
    ConditionSuggestion,
    CriterionAssessment,
    DeckDraft,
    GenericDraft,
    Section,
    Slide,
    TierRecommendation,
)
from gtm_studio.domain.errors import InvalidInputError, NotFoundError
from gtm_studio.domain.freshness import FreshnessRules
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.llm import GenerationRequest, LLMRefusalError, LLMTruncatedError
from gtm_studio.domain.solution import Solution
from gtm_studio.services.activity import ActivityService
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.context import ContextService
from gtm_studio.services.drafts import DraftService
from gtm_studio.services.freshness import FreshnessService
from gtm_studio.services.generation import (
    AssetService,
    GenerationFailedError,
    GenerationService,
    GenerationSettings,
)
from gtm_studio.services.identity import IdentityService, SeedSummary
from gtm_studio.services.llm import LlmService
from gtm_studio.services.ports import SlideCounter, UnitOfWorkFactory
from gtm_studio.services.solutions import SolutionService
from gtm_studio.settings import REPO_ROOT

PMM_ID = "00000000-0000-4000-8000-000000000003"
PRODUCT_ID = (
    "00000000-0000-4000-8000-000000000004"  # the only role that sets a tier in the real catalog (S36)
)
REAL = load_catalog(REPO_ROOT / "gtm_catalog")
_DECIDER = REAL.tier_decider()
assert _DECIDER is not None
DECIDER_KEY = _DECIDER.spec.key
MARKER_TEXT = "Zebra-crossing sentence that only the draft holds"


def _applies(asset_key: str, tier_key: str) -> bool:
    triggered = {key for trigger in REAL.triggers_for(tier_key) for key in trigger.assets}
    return asset_key in {*REAL.core_assets(tier_key), *REAL.optional_assets(tier_key), *triggered}


CASES = [
    (key, tier.key)
    for key, asset in sorted(REAL.asset_types.items())
    if asset.spec.family in FAMILIES
    for tier in REAL.tiers_by_rank()
    if _applies(key, tier.key)
]
UNSUPPORTED = sorted(key for key, a in REAL.asset_types.items() if a.spec.family not in FAMILIES)
A_GENERIC = next(key for key, _ in CASES if REAL.asset_types[key].spec.family == "generic_doc")


@pytest.fixture
def pmm(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    actor = IdentityService(uow_factory).get_actor(PMM_ID)
    assert actor is not None
    return actor


@pytest.fixture
def product(uow_factory: UnitOfWorkFactory, seeded: SeedSummary) -> Actor:
    actor = IdentityService(uow_factory).get_actor(PRODUCT_ID)
    assert actor is not None
    return actor


@pytest.fixture
def catalog(uow_factory: UnitOfWorkFactory) -> CatalogService:
    service = CatalogService(FileCatalogSource(REPO_ROOT / "gtm_catalog"), uow_factory)
    service.load_initial()
    assert service.state == "ok"
    return service


@pytest.fixture
def context(uow_factory: UnitOfWorkFactory) -> ContextService:
    return ContextService(uow_factory)


@pytest.fixture
def make_solution(
    uow_factory: UnitOfWorkFactory,
    catalog: CatalogService,
    context: ContextService,
    pmm: Actor,
    product: Actor,
) -> Callable[..., Solution]:
    def make(tier_key: str | None = None) -> Solution:
        solutions = SolutionService(uow_factory, catalog)
        solution = solutions.create(pmm, "Recording pause")
        context.add_note(pmm, solution.id, "Agents can pause and resume a call recording.", "What changes")
        context.add_note(pmm, solution.id, "Contact center supervisors in every region.", "Audience")
        if tier_key is not None:
            solution = solutions.set_tier(product, solution.id, tier_key)
        return solution

    return make


@pytest.fixture
def build(uow_factory: UnitOfWorkFactory, catalog: CatalogService) -> Callable[[MockLLM], GenerationService]:
    policy = load_writer_policy(REPO_ROOT / "config" / "prompts")

    def make(client: MockLLM) -> GenerationService:
        return GenerationService(
            uow_factory,
            LlmService(client, uow_factory),
            catalog,
            policy,
            GenerationSettings(max_context_chars=120_000, route_max_tokens={"writer": 16_000}),
        )

    return make


@pytest.fixture
def build_counted(
    uow_factory: UnitOfWorkFactory, catalog: CatalogService
) -> Callable[[SlideCounter], GenerationService]:
    """A writer with a slide counter wired in, as the worker wires it."""
    policy = load_writer_policy(REPO_ROOT / "config" / "prompts")

    def make(counter: SlideCounter) -> GenerationService:
        return GenerationService(
            uow_factory,
            LlmService(MockLLM(), uow_factory),
            catalog,
            policy,
            GenerationSettings(max_context_chars=120_000, route_max_tokens={"writer": 16_000}),
            slide_counter=counter,
        )

    return make


def _events(uow_factory: UnitOfWorkFactory, solution_id: str) -> list[dict[str, object]]:
    filters = AuditFilters(entity_type="solution", entity_id=solution_id, action_prefix="asset.")
    return [event.details for event in ActivityService(uow_factory).list_events(filters, limit=100).items]


# ------------------------------------------------------------------- happy path
def test_the_real_catalog_has_both_families_and_an_unsupported_one() -> None:
    assert {REAL.asset_types[key].spec.family for key, _ in CASES} == set(FAMILIES)
    assert set(FAMILIES) <= KNOWN_FAMILIES
    assert UNSUPPORTED  # the launch video, until its family is drafted


@pytest.mark.parametrize(("asset_key", "tier_key"), CASES)
def test_a_draft_is_stored_for_each_defined_asset_type_at_each_tier_it_applies_to(
    asset_key: str,
    tier_key: str,
    make_solution: Callable[..., Solution],
    context: ContextService,
    build: Callable[[MockLLM], GenerationService],
    db_session: Session,
) -> None:
    solution = make_solution(tier_key)
    snapshot = context.build_snapshot(None, solution.id)
    client = MockLLM()

    result = build(client).generate_asset(None, solution.id, asset_key, snapshot.snapshot.id)

    version = result.version
    spec = REAL.asset_types[asset_key].spec
    assert (version.asset_type_key, version.version, version.tier_key) == (asset_key, 1, tier_key)
    assert version.snapshot_id == snapshot.snapshot.id
    assert version.snapshot_hash == snapshot.snapshot.content_hash
    assert version.catalog_version_hash == REAL.version_hash
    hashes = {fact.id: fact.value_hash for fact in snapshot.facts}
    assert version.manifest  # MockLLM cites the facts it finds in the prompt
    assert all(hashes[fact_id] == value_hash for fact_id, value_hash in version.manifest)
    assert version.checks["grounding"]["ok"] is True
    assert version.rendered_md.startswith("# ")
    assert FAMILIES[spec.family].model_validate(version.content)

    (request,) = client.calls
    assert (request.purpose, request.route, request.effort) == (asset_key, spec.route, spec.effort)
    assert request.output_model is FAMILIES[spec.family]
    call = db_session.scalars(select(LlmCall).where(LlmCall.id == version.llm_call_id)).one()
    assert (call.purpose, call.status, call.catalog_version) == (asset_key, "ok", REAL.version_hash)


def test_the_tier_decider_drafts_without_a_tier_and_never_sets_it(
    make_solution: Callable[..., Solution],
    context: ContextService,
    build: Callable[[MockLLM], GenerationService],
    uow_factory: UnitOfWorkFactory,
    catalog: CatalogService,
) -> None:
    solution = make_solution()
    snapshot = context.build_snapshot(None, solution.id)
    tier_key = REAL.tiers_by_rank()[0].key

    def answer(request: GenerationRequest) -> BaseModel:
        return TierRecommendation(
            recommended_tier=tier_key,
            summary=Claim(text="Big.", fact_ids=["F:note.1"]),
            confidence="low",
            confidence_reason=Claim(text="Few facts.", fact_ids=["F:note.1"]),
            criteria=[CriterionAssessment(criterion="c", level="high", fits_tier=tier_key, evidence=[])],
            neighbours=[],
            missing_inputs=["How many customers?"],
            conditions_suggested=[],
        )

    result = build(MockLLM(answer)).generate_asset(None, solution.id, DECIDER_KEY, snapshot.snapshot.id)

    assert result.version.tier_key is None
    assert result.version.checks["tier"] == {
        "ok": True,
        "recommended_tier": tier_key,
        "unknown_conditions": [],
        "conditions_not_at_tier": [],
    }
    label = next(t.label for t in REAL.tiers.tiers if t.key == tier_key)
    assert result.version.rendered_md.startswith(f"# Tier recommendation: {label}\n")
    assert result.version.missing_inputs == ["How many customers?"]
    assert SolutionService(uow_factory, catalog).get(solution.id).tier_key is None


def test_a_recommended_tier_the_catalog_lacks_is_a_soft_failure(
    make_solution: Callable[..., Solution],
    context: ContextService,
    build: Callable[[MockLLM], GenerationService],
) -> None:
    solution = make_solution()
    snapshot = context.build_snapshot(None, solution.id)
    result = build(MockLLM()).generate_asset(None, solution.id, DECIDER_KEY, snapshot.snapshot.id)
    tier = result.version.checks["tier"]
    assert tier["ok"] is False and "not a tier" in tier["message"]
    assert result.version.version == 1  # stored all the same


def test_a_second_draft_is_version_2_and_version_1_stays(
    make_solution: Callable[..., Solution],
    context: ContextService,
    build: Callable[[MockLLM], GenerationService],
    uow_factory: UnitOfWorkFactory,
    pmm: Actor,
) -> None:
    solution = make_solution(REAL.tiers_by_rank()[-1].key)
    first_snapshot = context.build_snapshot(None, solution.id)
    service = build(MockLLM())
    first = service.generate_asset(pmm, solution.id, A_GENERIC, first_snapshot.snapshot.id).version
    context.add_note(pmm, solution.id, "It is generally available.", "Availability")
    second_snapshot = context.build_snapshot(None, solution.id)
    second = service.generate_asset(pmm, solution.id, A_GENERIC, second_snapshot.snapshot.id).version

    assert (first.version, second.version) == (1, 2)
    assert first.asset_id == second.asset_id
    assert second.created_by_user_id == pmm.id
    assert second.snapshot_hash != first.snapshot_hash
    assert AssetService(uow_factory).list_versions(solution.id) == [first, second]


# --------------------------------------------------------------------- refusals
def test_an_undefined_type_an_unsupported_family_and_a_missing_tier_are_invalid_input(
    make_solution: Callable[..., Solution],
    context: ContextService,
    build: Callable[[MockLLM], GenerationService],
) -> None:
    solution = make_solution()
    snapshot_id = context.build_snapshot(None, solution.id).snapshot.id
    client = MockLLM()
    service = build(client)

    with pytest.raises(InvalidInputError, match="not defined yet"):
        service.generate_asset(None, solution.id, "no_such_asset", snapshot_id)
    with pytest.raises(InvalidInputError, match="not supported yet"):
        service.generate_asset(None, solution.id, UNSUPPORTED[0], snapshot_id)
    with pytest.raises(InvalidInputError, match="needs a confirmed tier"):
        service.generate_asset(None, solution.id, A_GENERIC, snapshot_id)
    assert client.calls == []


def test_a_snapshot_of_another_solution_is_not_found(
    make_solution: Callable[..., Solution],
    context: ContextService,
    build: Callable[[MockLLM], GenerationService],
) -> None:
    tier_key = REAL.tiers_by_rank()[-1].key
    one, other = make_solution(tier_key), make_solution(tier_key)
    other_snapshot = context.build_snapshot(None, other.id).snapshot.id
    with pytest.raises(NotFoundError, match="no such snapshot"):
        build(MockLLM()).generate_asset(None, one.id, A_GENERIC, other_snapshot)
    with pytest.raises(NotFoundError, match="no such solution"):
        build(MockLLM()).generate_asset(None, "nope", A_GENERIC, other_snapshot)


@pytest.mark.parametrize("error", [LLMRefusalError("no"), LLMTruncatedError("cut")])
def test_a_refusal_or_truncation_is_a_failed_result_and_stores_no_version(
    error: Exception,
    make_solution: Callable[..., Solution],
    context: ContextService,
    build: Callable[[MockLLM], GenerationService],
    db_session: Session,
) -> None:
    solution = make_solution(REAL.tiers_by_rank()[-1].key)
    snapshot_id = context.build_snapshot(None, solution.id).snapshot.id
    assert isinstance(error, LLMRefusalError | LLMTruncatedError)
    with pytest.raises(GenerationFailedError):
        build(MockLLM.raising(error)).generate_asset(None, solution.id, A_GENERIC, snapshot_id)
    assert db_session.scalar(select(func.count()).select_from(AssetVersionRow)) == 0
    statuses = db_session.scalars(select(LlmCall.status)).all()
    assert statuses == ["refusal" if isinstance(error, LLMRefusalError) else "truncated"]


# ------------------------------------------------------------------ the checks
def test_a_draft_citing_an_unknown_id_is_stored_but_flagged(
    make_solution: Callable[..., Solution],
    context: ContextService,
    build: Callable[[MockLLM], GenerationService],
) -> None:
    solution = make_solution(REAL.tiers_by_rank()[-1].key)
    snapshot_id = context.build_snapshot(None, solution.id).snapshot.id
    draft = GenericDraft(
        title="T",
        sections=[
            Section(heading="H", claims=[Claim(text="Made up.", fact_ids=["F:note.1", "F:aha.invented"])])
        ],
        missing_inputs=[],
    )
    version = build(MockLLM([draft])).generate_asset(None, solution.id, A_GENERIC, snapshot_id).version
    grounding = version.checks["grounding"]
    assert grounding["ok"] is False
    assert [item["fact_id"] for item in grounding["unknown_ids"]] == ["F:aha.invented"]
    assert [fact_id for fact_id, _ in version.manifest] == ["F:note.1"]  # only cited facts that exist


def test_a_uk_spelling_in_a_draft_is_a_soft_brand_finding_with_the_us_word(
    make_solution: Callable[..., Solution],
    context: ContextService,
    build: Callable[[MockLLM], GenerationService],
    uow_factory: UnitOfWorkFactory,
) -> None:
    solution = make_solution(REAL.tiers_by_rank()[-1].key)
    snapshot_id = context.build_snapshot(None, solution.id).snapshot.id
    draft = GenericDraft(
        title="T",
        sections=[
            Section(
                heading="H",
                claims=[Claim(text="Contact centres and organised teams.", fact_ids=["F:note.1"])],
            )
        ],
        missing_inputs=[],
    )
    result = build(MockLLM([draft])).generate_asset(None, solution.id, A_GENERIC, snapshot_id)

    brand = result.version.checks["brand"]
    assert brand["ok"] is True and brand["hard"] == []  # a soft flag never fails the draft
    found = [(f["rule"], f["matched"], f["suggestion"], f["path"]) for f in brand["soft"]]
    assert found == [
        ("spelling", "centres", "centers", "sections[0].claims[0].text"),
        ("spelling", "organised", "organized", "sections[0].claims[0].text"),
    ]
    (details,) = _events(uow_factory, solution.id)
    assert details["brand_soft"] == 2 and "centres" not in json.dumps(details)  # counts only


def test_the_audit_event_holds_ids_and_counts_and_no_draft_text(
    make_solution: Callable[..., Solution],
    context: ContextService,
    build: Callable[[MockLLM], GenerationService],
    uow_factory: UnitOfWorkFactory,
) -> None:
    solution = make_solution(REAL.tiers_by_rank()[-1].key)
    snapshot_id = context.build_snapshot(None, solution.id).snapshot.id
    draft = GenericDraft(
        title=MARKER_TEXT,
        sections=[
            Section(
                heading=MARKER_TEXT, claims=[Claim(text=f"{MARKER_TEXT}. Utilize it.", fact_ids=["F:note.1"])]
            )
        ],
        missing_inputs=[MARKER_TEXT],
    )
    result = build(MockLLM([draft])).generate_asset(None, solution.id, A_GENERIC, snapshot_id)

    (details,) = _events(uow_factory, solution.id)
    assert details["asset_version_id"] == result.version.id
    assert details["version"] == 1
    assert details["llm_call_id"] == result.version.llm_call_id
    assert details["input_tokens"] == result.usage.input_tokens > 0
    assert details["grounding_ok"] is True
    assert details["brand_soft"] == len(result.version.checks["brand"]["soft"]) >= 1
    text = json.dumps(details)
    assert MARKER_TEXT not in text and "Utilize" not in text
    assert AuditAction.ASSET_DRAFT_GENERATED == "asset.draft_generated"


def test_a_failed_audit_event_stores_no_version(
    make_solution: Callable[..., Solution],
    context: ContextService,
    catalog: CatalogService,
    uow_factory: UnitOfWorkFactory,
    audit_fails: UnitOfWorkFactory,
    db_session: Session,
) -> None:
    solution = make_solution(REAL.tiers_by_rank()[-1].key)
    snapshot_id = context.build_snapshot(None, solution.id).snapshot.id
    service = GenerationService(
        audit_fails,
        LlmService(MockLLM(), uow_factory),
        catalog,
        load_writer_policy(REPO_ROOT / "config" / "prompts"),
        GenerationSettings(max_context_chars=120_000, route_max_tokens={"writer": 16_000}),
    )
    with pytest.raises(RuntimeError, match="audit failed"):
        service.generate_asset(None, solution.id, A_GENERIC, snapshot_id)
    assert db_session.scalar(select(func.count()).select_from(AssetVersionRow)) == 0


def test_a_suggested_condition_the_catalog_lacks_or_that_misses_the_tier_is_a_soft_failure(
    make_solution: Callable[..., Solution],
    context: ContextService,
    build: Callable[[MockLLM], GenerationService],
) -> None:
    top = REAL.tiers_by_rank()[0].key
    scoped = next(t for t in REAL.tiers.triggers if t.tiers is not None and top not in t.tiers)
    everywhere = [t for t in REAL.tiers.triggers if t.tiers is None]
    reason = Claim(text="Because.", fact_ids=["F:note.1"])
    suggestions = [ConditionSuggestion(condition=scoped.label, reason=reason)]
    suggestions += [ConditionSuggestion(condition=t.label.upper(), reason=reason) for t in everywhere[:1]]
    suggestions.append(ConditionSuggestion(condition="Not a condition", reason=reason))
    draft = TierRecommendation(
        recommended_tier=top,
        summary=reason,
        confidence="high",
        confidence_reason=reason,
        criteria=[],
        neighbours=[],
        missing_inputs=[],
        conditions_suggested=suggestions,
    )
    solution = make_solution()
    snapshot_id = context.build_snapshot(None, solution.id).snapshot.id
    check = (
        build(MockLLM([draft]))
        .generate_asset(None, solution.id, DECIDER_KEY, snapshot_id)
        .version.checks["tier"]
    )
    assert check["ok"] is False
    assert check["conditions_not_at_tier"] == [scoped.label]
    assert check["unknown_conditions"] == ["Not a condition"]  # labels match whatever their case


# ------------------------------------------------------------- S34b families
def _battlecard_tier() -> str:
    return next(t.key for t in REAL.tiers_by_rank() if "battlecard" in REAL.core_assets(t.key))


def test_a_battlecard_comparison_must_cite_a_competitor_fact_from_the_profile(
    make_solution: Callable[..., Solution],
    build: Callable[[MockLLM], GenerationService],
    uow_factory: UnitOfWorkFactory,
    catalog: CatalogService,
) -> None:
    """The battlecard's snapshot holds the shared competitor profile (S13c): a comparison that cites one of
    its facts passes the structure check, one that cites only a note is flagged, and both are stored."""
    solution = make_solution(_battlecard_tier())
    snapshot = ContextService(uow_factory, catalog=catalog).build_snapshot(None, solution.id)
    profile_id = next(f.id for f in snapshot.facts if f.keypath.startswith("competitor."))
    note = Claim(text="Agents pause recordings.", fact_ids=["F:note.1"])
    draft = BattlecardDraft(
        title="Recording pause",
        overview=[note],
        competitors=[],
        where_we_win=[
            Comparison(text="Sourced.", competitor="A rival", fact_ids=["F:note.1", profile_id]),
            Comparison(text="Unsourced.", competitor="A rival", fact_ids=["F:note.1"]),
        ],
        where_we_lose=[],
        objections=[],
        proof_points=[],
        talk_track=[],
        missing_inputs=[],
    )
    version = (
        build(MockLLM([draft])).generate_asset(None, solution.id, "battlecard", snapshot.snapshot.id).version
    )
    structure = version.checks["structure"]
    assert structure["ok"] is False
    assert [(f["rule"], f["path"]) for f in structure["findings"]] == [
        ("comparison_without_competitor_fact", "where_we_win[1]")
    ]
    assert version.checks["grounding"]["ok"] is True
    assert profile_id in [fact_id for fact_id, _ in version.manifest]
    assert "## Where we differ" in version.rendered_md
    (details,) = _events(uow_factory, solution.id)
    assert details["structure_findings"] == 1


def test_a_deck_icon_outside_the_catalog_list_fails_the_visuals_check(
    make_solution: Callable[..., Solution],
    context: ContextService,
    build: Callable[[MockLLM], GenerationService],
) -> None:
    tier = next(t.key for t in REAL.tiers_by_rank() if "pitch_deck" in REAL.core_assets(t.key))
    solution = make_solution(tier)
    snapshot_id = context.build_snapshot(None, solution.id).snapshot.id
    known = REAL.brand.icons[0].key
    note = ["F:note.1"]

    def slide(icon: str) -> Slide:
        return Slide(
            title=Claim(text="Agents can pause a recording", fact_ids=note),
            layout="message",
            icon=icon,
            body=[],
            chart=None,
            diagram=None,
            speaker_notes=[],
        )

    draft = DeckDraft(title="Deck", slides=[slide(known), slide("not_an_icon")], missing_inputs=[])
    version = build(MockLLM([draft])).generate_asset(None, solution.id, "pitch_deck", snapshot_id).version
    visuals = version.checks["visuals"]
    assert visuals["ok"] is False
    assert [(f["rule"], f["path"]) for f in visuals["findings"]] == [("unknown_icon", "slides[1].icon")]


def test_a_generic_draft_has_no_structure_check(
    make_solution: Callable[..., Solution],
    context: ContextService,
    build: Callable[[MockLLM], GenerationService],
) -> None:
    solution = make_solution(REAL.tiers_by_rank()[-1].key)
    snapshot_id = context.build_snapshot(None, solution.id).snapshot.id
    version = build(MockLLM()).generate_asset(None, solution.id, A_GENERIC, snapshot_id).version
    assert "structure" not in version.checks


# --------------------------------------------------------------- slide limit (S40b)
A_LIMITED = next(
    key
    for key, asset in REAL.asset_types.items()
    if (asset.spec.length or {}).get("max_slides") and "pptx" in asset.spec.formats
)
A_UNLIMITED = next(
    key
    for key, asset in REAL.asset_types.items()
    if not asset.spec.length and asset.spec.family == "generic_doc"
)


@pytest.mark.parametrize(("slides", "ok"), [(12, False), (10, True), (3, True)])
def test_the_rendered_slide_count_is_checked_against_the_limit_and_never_fails_the_draft(
    make_solution: Callable[..., Solution],
    context: ContextService,
    build_counted: Callable[[SlideCounter], GenerationService],
    uow_factory: UnitOfWorkFactory,
    slides: int,
    ok: bool,
) -> None:
    solution = make_solution(REAL.tiers_by_rank()[-1].key)
    snapshot_id = context.build_snapshot(None, solution.id).snapshot.id
    limit = (REAL.asset_types[A_LIMITED].spec.length or {})["max_slides"]
    asked: list[tuple[str, dict[str, object]]] = []

    def counter(family: str, content: dict[str, object]) -> int | None:
        asked.append((family, content))
        return slides

    version = build_counted(counter).generate_asset(None, solution.id, A_LIMITED, snapshot_id).version

    assert version.checks["length"] == {"ok": ok, "slides": slides, "max_slides": limit}
    assert [family for family, _ in asked] == [REAL.asset_types[A_LIMITED].spec.family]
    assert asked[0][1]["title"] == version.content["title"]  # it is asked about the stored draft
    assert [event["length_ok"] for event in _events(uow_factory, solution.id)] == [ok]


def test_no_slide_check_without_a_limit_a_count_or_a_counter(
    make_solution: Callable[..., Solution],
    context: ContextService,
    build_counted: Callable[[SlideCounter], GenerationService],
    build: Callable[[MockLLM], GenerationService],
) -> None:
    solution = make_solution(REAL.tiers_by_rank()[-1].key)
    snapshot_id = context.build_snapshot(None, solution.id).snapshot.id
    calls: list[str] = []

    def counter(family: str, content: dict[str, object]) -> int | None:
        calls.append(family)
        return None  # a family with no PPTX renderer

    no_limit = build_counted(counter).generate_asset(None, solution.id, A_UNLIMITED, snapshot_id).version
    no_count = build_counted(counter).generate_asset(None, solution.id, A_LIMITED, snapshot_id).version
    no_counter = build(MockLLM()).generate_asset(None, solution.id, A_LIMITED, snapshot_id).version

    assert calls == [REAL.asset_types[A_LIMITED].spec.family]  # the unlimited asset is never counted
    assert all("length" not in version.checks for version in (no_limit, no_count, no_counter))


def test_a_renderable_version_carries_the_asset_types_slide_limit(
    make_solution: Callable[..., Solution],
    context: ContextService,
    catalog: CatalogService,
    build: Callable[[MockLLM], GenerationService],
    uow_factory: UnitOfWorkFactory,
    freshness_rules: FreshnessRules,
) -> None:
    """The render route hands this to the PPTX renderer, which flags a deck over it in the notes."""
    solution = make_solution(REAL.tiers_by_rank()[-1].key)
    snapshot_id = context.build_snapshot(None, solution.id).snapshot.id
    limited = build(MockLLM()).generate_asset(None, solution.id, A_LIMITED, snapshot_id).version
    unlimited = build(MockLLM()).generate_asset(None, solution.id, A_UNLIMITED, snapshot_id).version
    drafts = DraftService(
        uow_factory, catalog, FreshnessService(uow_factory, catalog, context, freshness_rules)
    )

    assert (
        drafts.get_version(limited.id).max_slides
        == (REAL.asset_types[A_LIMITED].spec.length or {})["max_slides"]
    )
    assert drafts.get_version(unlimited.id).max_slides is None
