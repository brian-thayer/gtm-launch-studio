"""Drafting one asset: snapshot in, a checked and stored draft version out (S34, ADR-0007).

Code decides, the model drafts (invariant 1): this service checks the asset type, its family and the tier,
assembles the prompt (S31), asks the model once, runs the deterministic grounding and brand checks, and
stores the result. It never changes the solution's tier, whatever a tier recommendation says, and it never
approves anything: every version it stores starts as a draft nobody has reviewed. It is started only by an
explicit action (invariant 2): a person's request (S32) or `gtm solution generate`.

The model is called **outside** any transaction; the version, its manifest and the audit event are written
afterwards in one unit of work.
"""

from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from gtm_studio.domain.asset import AssetVersionView, NewAssetVersion
from gtm_studio.domain.audit import AuditAction
from gtm_studio.domain.catalog import AssetType, AssetTypeSpec, Catalog
from gtm_studio.domain.checks import (
    BrandResult,
    GroundingResult,
    StructureResult,
    check_grounding,
    check_slides,
    check_structure,
    check_visuals,
    lint_draft,
)
from gtm_studio.domain.clock import utcnow
from gtm_studio.domain.competitors import KEYPATH_PREFIX as COMPETITOR_PREFIX
from gtm_studio.domain.drafting import (
    FAMILIES,
    BattlecardDraft,
    DeckDraft,
    TierRecommendation,
    render_markdown,
)
from gtm_studio.domain.errors import ConflictError, InvalidInputError, NotFoundError
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.llm import (
    Effort,
    GenerationRequest,
    LLMRefusalError,
    LLMTruncatedError,
    Usage,
)
from gtm_studio.domain.prompting import FactForPrompt, assemble
from gtm_studio.domain.solution import FactView
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.freshness import what_changed_for_next_draft
from gtm_studio.services.llm import LlmService
from gtm_studio.services.ports import SlideCounter, UnitOfWorkFactory
from gtm_studio.services.reviews import feedback_for_next_draft
from gtm_studio.services.solutions import SOLUTION_ENTITY

_EFFORTS: dict[str, Effort] = {"low": "low", "medium": "medium", "high": "high"}


class GenerationFailedError(ConflictError):
    """The model gave no usable draft (a refusal, or an answer cut off at the token limit). The call is in
    ``llm_calls``; nothing else was stored. V1 does not retry or revise by itself."""


@dataclass(frozen=True)
class GenerationSettings:
    """``max_context_chars`` is ``GTM_MAX_CONTEXT_CHARS``; ``route_max_tokens`` is each model route's
    ``max_tokens`` ceiling from ``models.yaml``, which a draft asks for in full."""

    max_context_chars: int
    route_max_tokens: Mapping[str, int]


@dataclass(frozen=True)
class GenerationResult:
    version: AssetVersionView
    usage: Usage
    model: str


class GenerationService:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        llm: LlmService,
        catalog: CatalogService,
        policy_text: str,
        settings: GenerationSettings,
        clock: Callable[[], datetime] = utcnow,
        slide_counter: SlideCounter | None = None,
    ) -> None:
        self._uow_factory = uow_factory
        self._llm = llm
        self._catalog = catalog
        self._policy_text = policy_text
        self._settings = settings
        self._clock = clock
        self._slide_counter = slide_counter

    def generate_asset(
        self,
        actor: Actor | None,
        solution_id: str,
        asset_key: str,
        snapshot_id: str,
        *,
        job_id: str | None = None,
    ) -> GenerationResult:
        """Draft ``asset_key`` from the facts ``snapshot_id`` froze and store it as the asset's next version.

        ``InvalidInputError`` for an asset type the catalog does not define, a family that is not supported
        yet, an effort or route that can't be used, or a missing tier (only the asset that decides the tier
        drafts without one). ``NotFoundError`` for an unknown solution or a snapshot of another solution.
        ``ContextTooLargeError`` when the facts are over the budget, ``GenerationFailedError`` when the model
        refuses or is cut off; an ``LLMProviderError`` passes through. ``actor`` is None for the system.
        """
        catalog = self._catalog.current
        asset = catalog.asset_types.get(asset_key)
        if asset is None:
            raise InvalidInputError(f"asset type {asset_key!r} is not defined yet")
        spec = asset.spec
        output_model = FAMILIES.get(spec.family)
        if output_model is None:
            raise InvalidInputError(f"the {spec.family!r} family is not supported yet")
        effort = _EFFORTS.get(spec.effort)
        if effort is None:
            raise InvalidInputError(f"effort {spec.effort!r} is not supported yet")
        max_tokens = self._settings.route_max_tokens.get(spec.route)
        if max_tokens is None:
            raise InvalidInputError(f"no model route {spec.route!r} is configured")

        with self._uow_factory() as uow:
            solution = uow.solutions.get(solution_id)
            if solution is None:
                raise NotFoundError("no such solution")
            snapshot = uow.context.get_snapshot(snapshot_id)
            if snapshot is None or snapshot.solution_id != solution_id:
                raise NotFoundError("no such snapshot")
            facts = uow.context.snapshot_facts(snapshot_id)
            # A reviewer who sent the previous version back is read here, as the draft starts (S36).
            feedback = feedback_for_next_draft(uow, catalog, solution_id, asset_key)
            # What changed since the version this one replaces, for the facts it cited (S37).
            what_changed = what_changed_for_next_draft(uow, catalog, solution_id, asset_key, facts)
        tier_key = solution.tier_key
        if tier_key is None and spec.decides != "tier":
            raise InvalidInputError(
                f"asset {asset_key!r} needs a confirmed tier: set the solution's tier first"
            )

        assembled = assemble(
            catalog,
            asset_key,
            tier_key,
            [FactForPrompt.from_view(fact) for fact in facts],
            self._policy_text,
            max_context_chars=self._settings.max_context_chars,
            feedback=feedback,
            what_changed=what_changed,
        )
        request = GenerationRequest(
            purpose=asset_key,
            route=spec.route,
            effort=effort,
            system_blocks=assembled.system_blocks,
            user=assembled.user,
            output_model=output_model,
            max_tokens=max_tokens,
        )
        try:
            recorded = self._llm.generate_recorded(
                actor, request, job_id=job_id, catalog_version=catalog.version_hash
            )
        except LLMRefusalError:
            raise GenerationFailedError("the model declined to draft this asset") from None
        except LLMTruncatedError:
            raise GenerationFailedError("the draft was cut off at the token limit") from None
        draft = recorded.result.parsed
        if not isinstance(draft, output_model):
            raise GenerationFailedError("the model's answer is not a draft of this asset")

        hashes = {fact.id: fact.value_hash for fact in facts}
        grounding = check_grounding(draft, hashes)
        brand = lint_draft(draft, catalog.brand.terminology, spec.audience, spelling=catalog.brand.spelling)
        checks: dict[str, Any] = {"grounding": _grounding_json(grounding), "brand": _brand_json(brand)}
        if isinstance(draft, TierRecommendation):
            checks["tier"] = _tier_check(catalog, draft)
        if isinstance(draft, BattlecardDraft | DeckDraft):
            structure = check_structure(draft, _competitor_fact_ids(catalog, facts))
            checks["structure"] = _structure_json(structure)
            visuals = check_visuals(draft, [icon.key for icon in catalog.brand.icons])
            checks["visuals"] = {"ok": visuals.ok, "findings": [asdict(item) for item in visuals.findings]}
        length = self._length_check(spec, draft)
        if length is not None:
            checks["length"] = length
        new = NewAssetVersion(
            snapshot_id=snapshot.id,
            snapshot_hash=snapshot.content_hash,
            catalog_version_hash=catalog.version_hash,
            tier_key=tier_key,
            content=draft.model_dump(mode="json"),
            rendered_md=render_markdown(draft, {tier.key: tier.label for tier in catalog.tiers.tiers}),
            manifest=[[fact_id, hashes[fact_id]] for fact_id in grounding.cited],
            checks=checks,
            missing_inputs=list(draft.missing_inputs),
            llm_call_id=recorded.call_id,
            created_by_user_id=actor.id if actor else None,
            aha_solution_id=solution.aha_solution_id,
            aha_reference=solution.aha_reference,
        )
        usage = recorded.result.usage
        with self._uow_factory() as uow:
            stored = uow.assets.get_or_create(solution_id, asset_key, at=self._clock())
            version = uow.assets.add_version(stored, new, at=self._clock())
            uow.audit.record(
                actor,
                AuditAction.ASSET_DRAFT_GENERATED,
                SOLUTION_ENTITY,
                solution_id,
                details=_audit_details(asset, version, usage, grounding, brand, checks, job_id),
            )
        return GenerationResult(version, usage, recorded.result.model)

    def _length_check(self, spec: AssetTypeSpec, draft: BaseModel) -> dict[str, Any] | None:
        """The rendered slide count against ``length.max_slides`` (S40b), for an asset that is offered as a
        PPTX and sets a limit. A warning, never a failure: nothing is cut or redrafted. None when there is no
        limit, no PPTX, no counter wired in, or the family has no PPTX renderer."""
        limit = (spec.length or {}).get("max_slides")
        if limit is None or "pptx" not in spec.formats or self._slide_counter is None:
            return None
        slides = self._slide_counter(spec.family, draft.model_dump(mode="json"))
        return None if slides is None else asdict(check_slides(slides, limit))


class AssetService:
    """Reads stored drafts."""

    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def list_versions(self, solution_id: str) -> list[AssetVersionView]:
        """Every draft version of the solution's assets, by asset type then version. ``NotFoundError`` for
        an unknown solution."""
        with self._uow_factory() as uow:
            if uow.solutions.get(solution_id) is None:
                raise NotFoundError("no such solution")
            return uow.assets.list_versions(solution_id)


def _grounding_json(result: GroundingResult) -> dict[str, Any]:
    return {
        "ok": result.ok,
        "unknown_ids": [asdict(item) for item in result.unknown_ids],
        "uncited_claims": [asdict(item) for item in result.uncited_claims],
    }


def _brand_json(result: BrandResult) -> dict[str, Any]:
    return {
        "ok": result.ok,
        "hard": [asdict(item) for item in result.hard],
        "soft": [asdict(item) for item in result.soft],
    }


def _structure_json(result: StructureResult) -> dict[str, Any]:
    return {"ok": result.ok, "findings": [asdict(item) for item in result.findings]}


def _competitor_fact_ids(catalog: Catalog, facts: list[FactView]) -> list[str]:
    """The snapshot's facts about competitors: the shared profile's (``competitor.`` keypaths), and any fact
    filed under a context key the profile can feed (a key whose sources include ``profile``, or that a
    profile field names). Which keys those are is catalog data, not code."""
    keys = set(catalog.competitors.context_keys()) | {
        key for key, context_key in catalog.context_keys.items() if "profile" in context_key.sources
    }
    return [
        fact.id
        for fact in facts
        if fact.keypath.startswith(COMPETITOR_PREFIX)
        or (fact.context_key is not None and fact.context_key in keys)
    ]


def _tier_check(catalog: Catalog, draft: TierRecommendation) -> dict[str, Any]:
    """Soft failures, noted and never applied: a recommended tier the catalog lacks, and a suggested
    condition that is not a when-needed condition of the catalog or does not apply at that tier."""
    known = {tier.key for tier in catalog.tiers.tiers}
    tier_ok = draft.recommended_tier in known
    triggers = {trigger.label.casefold(): trigger for trigger in catalog.tiers.triggers}
    unknown: list[str] = []
    wrong_tier: list[str] = []
    for suggestion in draft.conditions_suggested:
        trigger = triggers.get(suggestion.condition.strip().casefold())
        if trigger is None:
            unknown.append(suggestion.condition)
        elif tier_ok and trigger.tiers is not None and draft.recommended_tier not in trigger.tiers:
            wrong_tier.append(suggestion.condition)
    check: dict[str, Any] = {
        "ok": tier_ok and not unknown and not wrong_tier,
        "recommended_tier": draft.recommended_tier,
        "unknown_conditions": unknown,
        "conditions_not_at_tier": wrong_tier,
    }
    if not tier_ok:
        check["message"] = "the recommended tier is not a tier of the catalog"
    return check


def _audit_details(
    asset: AssetType,
    version: AssetVersionView,
    usage: Usage,
    grounding: GroundingResult,
    brand: BrandResult,
    checks: dict[str, Any],
    job_id: str | None,
) -> dict[str, Any]:
    """IDs, counts and flags only: never the draft's text, a claim, or a matched term."""
    details: dict[str, Any] = {
        "asset_id": version.asset_id,
        "asset_version_id": version.id,
        "asset_type_key": asset.spec.key,
        "version": version.version,
        "snapshot_id": version.snapshot_id,
        "snapshot_hash": version.snapshot_hash,
        "catalog_version_hash": version.catalog_version_hash,
        "tier_key": version.tier_key,
        "llm_call_id": version.llm_call_id,
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "cache_read_tokens": usage.cache_read_tokens,
        "cache_write_tokens": usage.cache_write_tokens,
        "grounding_ok": grounding.ok,
        "unknown_ids": len(grounding.unknown_ids),
        "uncited_claims": len(grounding.uncited_claims),
        "brand_hard": len(brand.hard),
        "brand_soft": len(brand.soft),
        "cited_facts": len(version.manifest),
    }
    if "tier" in checks:
        details["tier_ok"] = checks["tier"]["ok"]
    if "structure" in checks:
        details["structure_findings"] = len(checks["structure"]["findings"])
    if "visuals" in checks:
        details["visuals_findings"] = len(checks["visuals"]["findings"])
    if "length" in checks:
        details["length_ok"] = checks["length"]["ok"]
    if job_id is not None:
        details["job_id"] = job_id
    return details
