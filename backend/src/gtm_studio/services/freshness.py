"""Freshness in the app (S37, ADR-0003, ADR-0010): how out of date each draft is, and what a person can do
about it. A read model plus two explicit actions; it never queues a job (invariant 2).

- ``for_solutions`` is the batch the board, the lists and the pack read: the **latest** version of each asset
  of many solutions, in a fixed number of queries whatever the number of solutions.
- ``for_version`` is the full answer for one version (every changed fact with who, which import and when,
  and the history of keeps and deferrals).
- ``keep_current`` (the asset's approver roles only) records that a person accepted the draft against today's
  facts: the version is measured from them from then on, and its review state is untouched. ``defer``
  (anyone who can generate) records that a person chose to wait; it holds while the same changes are
  outstanding and lapses when a new change arrives.
- ``impact`` says which assets one import's changes made stale.

Severity is advice. Code decides (invariant 1): the rules are ``config/freshness.yaml``.
"""

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from gtm_studio.domain.asset import AssetVersionView
from gtm_studio.domain.audit import AuditAction
from gtm_studio.domain.catalog import Catalog
from gtm_studio.domain.changes import outcome_in
from gtm_studio.domain.clock import utcnow
from gtm_studio.domain.errors import ConflictError, NotFoundError, NotPermittedError
from gtm_studio.domain.freshness import (
    Freshness,
    FreshnessRules,
    FreshnessSummary,
    Severity,
    cited_keypaths,
    clean_defer_reason,
    diff,
    freshness,
    is_deferred,
    removed_keypaths,
)
from gtm_studio.domain.identity import Actor, Permission, can_approve
from gtm_studio.domain.prompting import ChangedFact, WhatChanged
from gtm_studio.domain.readiness import VersionInfo
from gtm_studio.domain.review import Decision as ReviewDecision
from gtm_studio.domain.review import ReviewState, clean_comment
from gtm_studio.domain.solution import FactView
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.context import ContextService
from gtm_studio.services.directory import UNKNOWN_USER, role_labels_by_key, role_names
from gtm_studio.services.launches import LaunchAccess
from gtm_studio.services.ports import UnitOfWork, UnitOfWorkFactory
from gtm_studio.services.reviews import require_latest_and_idle, review_stamps
from gtm_studio.services.solutions import SOLUTION_ENTITY

NOTHING_TO_KEEP = "this draft is up to date: there is nothing to keep"
NOTHING_TO_DEFER = "this draft is up to date: there is nothing to defer"
NO_IMPORT = "no such import"
_EPOCH = datetime.min.replace(tzinfo=UTC)


@dataclass(frozen=True)
class Measured:
    """One version's freshness with what the board needs beside it: whether the person chose to wait, and
    who made the latest change."""

    freshness: Freshness
    deferred: bool
    last_change_by_user_id: str | None

    @property
    def stale(self) -> bool:
        return self.freshness.stale

    @property
    def severity(self) -> Severity | None:
        return self.freshness.severity

    @property
    def summary(self) -> FreshnessSummary:
        return FreshnessSummary.of(self.freshness, deferred=self.deferred)


@dataclass(frozen=True)
class FreshnessAction:
    """A keep or a deferral in a version's history, naming the person behind it."""

    kind: Literal["keep", "defer"]
    reason: str
    by_user_id: str
    by_name: str
    at: datetime


@dataclass(frozen=True)
class VersionFreshness:
    """The full answer for one version. ``names`` maps every user ID in ``measured`` (who changed a fact) to a
    display name."""

    version_id: str
    solution_id: str
    asset_key: str
    version: int
    is_latest: bool
    measured: Measured
    names: Mapping[str, str]
    history: tuple[FreshnessAction, ...]
    can_keep: bool  # the actor holds an approver role for the asset and the version is stale and the latest


@dataclass(frozen=True)
class AssetImpact:
    asset_key: str
    severity: Severity
    changed_facts: tuple[str, ...]  # keypaths, those this import changed
    review_state: ReviewState
    deferred: bool


@dataclass(frozen=True)
class SolutionImpact:
    solution_id: str
    solution_name: str
    assets: tuple[AssetImpact, ...]


@dataclass(frozen=True)
class _Item:
    """One version to measure."""

    version_id: str
    solution_id: str
    asset_key: str
    snapshot_id: str
    tier_key: str | None
    manifest: tuple[tuple[str, str], ...]


class FreshnessService:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        catalog: CatalogService,
        context: ContextService,
        rules: FreshnessRules,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._uow_factory = uow_factory
        self._catalog = catalog
        self._context = context
        self._rules = rules
        self._clock = clock

    # ---- reads
    def for_solutions(self, solution_ids: Collection[str]) -> dict[tuple[str, str], Measured]:
        """The freshness of the newest version of each asset of these solutions, by ``(solution_id,
        asset_key)``. An asset with no draft is absent. Reads only; a fixed number of queries. With no catalog
        loaded the answer is empty."""
        ids = sorted(set(solution_ids))
        if not ids:
            return {}
        try:
            catalog = self._catalog.current
        except NotFoundError:
            return {}
        current = self._context.current_facts_many(ids)
        with self._uow_factory() as uow:
            latest = uow.assets.latest_versions(ids)
            items = [_item_of(info) for info in latest.values()]
            by_version = self._measure(uow, catalog, items, current)
        return {key: by_version[info.version_id] for key, info in latest.items()}

    def for_versions(self, versions: Sequence[AssetVersionView]) -> dict[str, Measured]:
        """The freshness of each of these stored versions (any, not only the newest), by version ID, in a
        fixed number of queries: what a list of one solution's drafts reads. With no catalog loaded the answer
        is empty."""
        if not versions:
            return {}
        try:
            catalog = self._catalog.current
        except NotFoundError:
            return {}
        current = self._context.current_facts_many({v.solution_id for v in versions})
        items = [
            _Item(
                v.id,
                v.solution_id,
                v.asset_type_key,
                v.snapshot_id,
                v.tier_key,
                tuple((entry[0], entry[1]) for entry in v.manifest),
            )
            for v in versions
        ]
        with self._uow_factory() as uow:
            return self._measure(uow, catalog, items, current)

    def for_version(self, actor: Actor, version_id: str) -> VersionFreshness:
        """The full freshness of one version, newest or not. ``NotFoundError`` for an unknown version or no
        loaded catalog."""
        catalog = self._catalog.current
        with self._uow_factory() as uow:
            version = uow.assets.get_version(version_id)
            if version is None:
                raise NotFoundError("no such draft")
        measured = self._measure_version(catalog, version)
        with self._uow_factory() as uow:
            newest = uow.assets.latest_versions([version.solution_id]).get(
                (version.solution_id, version.asset_type_key)
            )
            is_latest = newest is not None and newest.version_id == version.id
            reviews = [
                record
                for record in uow.reviews.history(version.solution_id, version.asset_type_key)
                if record.asset_version_id == version.id and record.decision is ReviewDecision.KEEP_CURRENT
            ]
            deferrals = uow.deferrals.history(version.id)
            fresh = measured.freshness
            wanted = {r.reviewer_user_id for r in reviews} | {d.deferred_by_user_id for d in deferrals}
            wanted |= {
                delta.origin.user_id
                for delta in (*fresh.changed, *fresh.removed)
                if delta.origin.user_id is not None
            }
            wanted |= {a.origin.user_id for a in fresh.added_required if a.origin.user_id is not None}
            names = {u.id: u.display_name for u in uow.identity.get_users(sorted(wanted))}
        actions = [
            FreshnessAction(
                "keep", r.comment, r.reviewer_user_id, names.get(r.reviewer_user_id, UNKNOWN_USER), r.at
            )
            for r in reviews
        ] + [
            FreshnessAction(
                "defer", d.reason, d.deferred_by_user_id, names.get(d.deferred_by_user_id, UNKNOWN_USER), d.at
            )
            for d in deferrals
        ]
        asset = catalog.asset_types.get(version.asset_type_key)
        may_keep = asset is not None and can_approve(
            actor, catalog.approver_roles_for(version.asset_type_key)
        )
        return VersionFreshness(
            version_id=version.id,
            solution_id=version.solution_id,
            asset_key=version.asset_type_key,
            version=version.version,
            is_latest=is_latest,
            measured=measured,
            names=names,
            history=tuple(sorted(actions, key=lambda action: action.at)),
            can_keep=bool(may_keep and is_latest and fresh.stale),
        )

    def is_stale(self, version_id: str) -> bool:
        """Whether the version is stale and has not been kept: what ``ReviewService`` checks before it
        approves. ``NotFoundError`` for an unknown version."""
        with self._uow_factory() as uow:
            version = uow.assets.get_version(version_id)
            if version is None:
                raise NotFoundError("no such draft")
        return self._measure_version(self._catalog.current, version).stale

    # ---- the explicit actions
    def keep_current(self, actor: Actor, version_id: str, reason: str | None) -> FreshnessAction:
        """Keep the draft as it is: the version is measured from today's facts and tier from now on, and its
        review state, an approval included, is untouched. Only a holder of one of the asset's approver roles
        may (invariant 4), and a reason is required.

        ``NotFoundError`` for an unknown version or no catalog; ``ConflictError`` for an asset type the
        catalog dropped, a version that is not the latest, a job in flight, a draft that is up to date, or two
        people deciding at once; ``NotPermittedError`` (403, naming the roles); ``InvalidInputError`` (422)
        for a missing reason. Writes one ``asset_reviews`` row and one ``asset.kept_current`` event in one
        unit of work, after the snapshot of today's facts is built (idempotent by content)."""
        catalog = self._catalog.current
        with self._uow_factory() as uow:
            version = uow.assets.get_version(version_id)
            if version is None:
                raise NotFoundError("no such draft")
            key = version.asset_type_key
            if key not in catalog.asset_types:
                raise ConflictError("this asset type is no longer in the catalog, so it can't be kept")
            roles = catalog.approver_roles_for(key)
            if not can_approve(actor, roles):
                name = catalog.asset_types[key].spec.name
                raise NotPermittedError(
                    f"Only {role_names(roles, role_labels_by_key(uow))} can keep {name} as it is."
                )
            note = clean_comment(ReviewDecision.KEEP_CURRENT, reason)
            require_latest_and_idle(uow, version)
        measured = self._measure_version(catalog, version)
        if not measured.stale:
            raise ConflictError(NOTHING_TO_KEEP)
        snapshot = self._context.build_snapshot(actor, version.solution_id)
        with self._uow_factory() as uow:
            # The checks above ran in another unit of work: a redraft or a job may have arrived since.
            require_latest_and_idle(uow, version)
            solution = uow.solutions.get(version.solution_id)
            record = uow.reviews.add(
                version.id,
                ReviewDecision.KEEP_CURRENT,
                note,
                actor.id,
                at=self._clock(),
                baseline_snapshot_id=snapshot.snapshot.id,
                baseline_tier_key=solution.tier_key if solution else None,
            )
            uow.audit.record(
                actor,
                AuditAction.ASSET_KEPT_CURRENT,
                SOLUTION_ENTITY,
                version.solution_id,
                details={
                    "review_id": record.id,
                    "asset_id": version.asset_id,
                    "asset_version_id": version.id,
                    "asset_type_key": key,
                    "version": version.version,
                    "baseline_snapshot_id": snapshot.snapshot.id,
                    "fingerprint": measured.freshness.fingerprint,
                    "severity": measured.severity,
                },
            )
        return FreshnessAction("keep", note, actor.id, actor.display_name, record.at)

    def defer(self, actor: Actor, version_id: str, reason: str | None) -> FreshnessAction:
        """Choose to wait on a stale draft. It is recorded with the fingerprint of the changes outstanding
        now, so it holds while they are the only ones and lapses when another arrives. Anyone who can generate
        assets may. The reason is optional.

        ``NotPermittedError`` without ``asset:generate``; ``NotFoundError`` for an unknown version;
        ``ConflictError`` for a version that is not the latest, a draft that is up to date, or two people
        deferring at once. Writes one ``asset_deferrals`` row and one ``asset.update_deferred`` event in one
        unit of work."""
        if Permission.ASSET_GENERATE not in actor.permissions:
            raise NotPermittedError("you may not generate assets, so you can't defer an update")
        catalog = self._catalog.current
        note = clean_defer_reason(reason)
        with self._uow_factory() as uow:
            version = uow.assets.get_version(version_id)
            if version is None:
                raise NotFoundError("no such draft")
            _require_latest(uow, version)
        measured = self._measure_version(catalog, version)
        if not measured.stale:
            raise ConflictError(NOTHING_TO_DEFER)
        with self._uow_factory() as uow:
            # The checks above ran in another unit of work: a redraft may have arrived since.
            _require_latest(uow, version)
            record = uow.deferrals.add(
                version.id, measured.freshness.fingerprint, note, actor.id, at=self._clock()
            )
            uow.audit.record(
                actor,
                AuditAction.ASSET_UPDATE_DEFERRED,
                SOLUTION_ENTITY,
                version.solution_id,
                details={
                    "deferral_id": record.id,
                    "asset_id": version.asset_id,
                    "asset_version_id": version.id,
                    "asset_type_key": version.asset_type_key,
                    "version": version.version,
                    "fingerprint": measured.freshness.fingerprint,
                    "severity": measured.severity,
                },
            )
        return FreshnessAction("defer", note, actor.id, actor.display_name, record.at)

    # ---- import impact
    def impact(self, actor: Actor, launch_id: str, import_id: str) -> list[SolutionImpact]:
        """For each solution the import left in the launch, the assets that are stale **because of** this
        import: a fact it wrote (changed, retired, or added for an asset that asks for it) is among the ones
        that make the asset stale now, so a change a later import made again, or a tier change, is not its
        doing. Each asset has its severity now, over all its changes. Reads only. ``NotFoundError`` for an
        unknown launch or import and for an import that never touched the launch."""
        with self._uow_factory() as uow:
            LaunchAccess.require_launch(uow, actor, launch_id)
            if uow.aha_imports.get(import_id) is None:
                raise NotFoundError(NO_IMPORT)
            rows = uow.aha_imports.solution_rows(import_id, launch_id)
            if not rows:
                raise NotFoundError(NO_IMPORT)
            solutions = uow.solutions.get_many([row.solution_id for row in rows])
            readable = [
                row.solution_id
                for row in rows
                if row.solution_id in solutions and outcome_in(row, launch_id) != "moved_out"
            ]
        measured = self.for_solutions(readable)
        with self._uow_factory() as uow:
            versions = uow.assets.latest_versions(readable)
            stamps = review_stamps(uow, [info.version_id for info in versions.values()])
        report: list[SolutionImpact] = []
        for solution_id in readable:
            assets: list[AssetImpact] = []
            for (sid, key), found in sorted(measured.items()):
                if sid != solution_id or not found.stale or found.severity is None:
                    continue
                hit = sorted(found.freshness.keypaths_from_import(import_id))
                if hit:
                    state = stamps[versions[(sid, key)].version_id].state
                    assets.append(AssetImpact(key, found.severity, tuple(hit), state, found.deferred))
            if assets:
                report.append(SolutionImpact(solution_id, solutions[solution_id].name, tuple(assets)))
        return sorted(report, key=lambda r: (r.solution_name.casefold(), r.solution_id))

    # ---- measuring
    def _measure_version(self, catalog: Catalog, version: AssetVersionView) -> Measured:
        current = self._context.current_facts_many([version.solution_id])
        item = _Item(
            version.id,
            version.solution_id,
            version.asset_type_key,
            version.snapshot_id,
            version.tier_key,
            tuple((entry[0], entry[1]) for entry in version.manifest),
        )
        with self._uow_factory() as uow:
            return self._measure(uow, catalog, [item], current)[version.id]

    def _measure(
        self,
        uow: UnitOfWork,
        catalog: Catalog,
        items: list[_Item],
        current: Mapping[str, list[FactView]],
    ) -> dict[str, Measured]:
        """Measure each item, by version ID, in a fixed number of queries."""
        ids = [item.version_id for item in items]
        keeps = uow.reviews.latest_keeps(ids)
        deferrals = uow.deferrals.latest_by_version(ids)
        baseline_of = {
            item.version_id: (keep.baseline_snapshot_id if (keep := keeps.get(item.version_id)) else None)
            or item.snapshot_id
            for item in items
        }
        snapshots = uow.context.snapshot_facts_many(set(baseline_of.values()))
        solutions = uow.solutions.get_many({item.solution_id for item in items})

        prepared: list[tuple[_Item, list[str], dict[str, FactView], dict[str, FactView], list[str]]] = []
        gone_by_solution: dict[str, set[str]] = {}
        for item in items:
            baseline = {fact.keypath: fact for fact in snapshots.get(baseline_of[item.version_id], [])}
            now = {fact.keypath: fact for fact in current.get(item.solution_id, [])}
            cited = cited_keypaths(item.manifest)
            gone = removed_keypaths(cited, baseline, now)
            if gone:
                gone_by_solution.setdefault(item.solution_id, set()).update(gone)
            prepared.append((item, cited, baseline, now, gone))
        wanted_keys = {key for keys in gone_by_solution.values() for key in keys}
        removals = uow.context.removals(list(gone_by_solution), wanted_keys) if wanted_keys else {}

        measured: dict[str, Measured] = {}
        for item, cited, baseline, now, gone in prepared:
            asset = catalog.asset_types.get(item.asset_key)
            solution = solutions.get(item.solution_id)
            keep = keeps.get(item.version_id)
            # The asset that recommends a tier isn't written for one, and a keep accepts the tier as it was
            # when the person kept the draft.
            version_tier = (
                None
                if asset is not None and asset.spec.decides == "tier"
                else (keep.baseline_tier_key if keep is not None else item.tier_key)
            )
            fresh = freshness(
                cited=cited,
                required_context=asset.spec.required_context if asset is not None else (),
                baseline=baseline,
                current=now,
                removals={
                    key: removals[(item.solution_id, key)]
                    for key in gone
                    if (item.solution_id, key) in removals
                },
                version_tier=version_tier,
                current_tier=solution.tier_key if solution else None,
                tier_changed_at=solution.tier_set_at if solution else None,
                rules=self._rules,
            )
            measured[item.version_id] = Measured(
                fresh, is_deferred(fresh, deferrals.get(item.version_id)), _last_change_by(fresh)
            )
        return measured


def what_changed_for_next_draft(
    uow: UnitOfWork, catalog: Catalog, solution_id: str, asset_key: str, facts: Collection[FactView]
) -> WhatChanged | None:
    """What the writer should read before it drafts the asset again: how the facts of the draft about to be
    written differ from the ones the newest version is measured against (its baseline), for the facts that
    version cited and the facts its asset type asks for. None when the asset has no draft yet, or nothing
    that touches it changed. ``facts`` are the draft's own snapshot, so the section describes exactly the
    context in the prompt."""
    newest = uow.assets.latest_versions([solution_id]).get((solution_id, asset_key))
    if newest is None:
        return None
    keep = uow.reviews.latest_keeps([newest.version_id]).get(newest.version_id)
    baseline_id = (keep.baseline_snapshot_id if keep else None) or newest.snapshot_id
    baseline = {f.keypath: f for f in uow.context.snapshot_facts_many([baseline_id]).get(baseline_id, [])}
    now = {fact.keypath: fact for fact in facts}
    asset = catalog.asset_types.get(asset_key)
    found = diff(
        cited_keypaths(newest.manifest),
        asset.spec.required_context if asset is not None else (),
        baseline,
        now,
        {},
    )
    if not (found.changed or found.removed or found.added_required):
        return None
    changes = tuple(
        ChangedFact(delta.change.label, delta.change.old or "", delta.change.new)
        for delta in (*found.changed, *found.removed)
    )
    return WhatChanged(newest.version, changes, tuple(added.label for added in found.added_required))


def _require_latest(uow: UnitOfWork, version: AssetVersionView) -> None:
    """Deferring waits on what is there: the version must be the asset's newest (409). A job in flight
    doesn't stop it, because waiting changes nothing the redraft would replace."""
    newest = uow.assets.latest_versions([version.solution_id]).get(
        (version.solution_id, version.asset_type_key)
    )
    if newest is None or newest.version_id != version.id:
        raise ConflictError("this is not the latest draft of the asset: look at the newest one")


def _item_of(info: VersionInfo) -> _Item:
    return _Item(
        info.version_id, info.solution_id, info.asset_key, info.snapshot_id, info.tier_key, info.manifest
    )


def _last_change_by(fresh: Freshness) -> str | None:
    """Who made the most recent change that makes the version stale, when that is known."""
    origins = [delta.origin for delta in (*fresh.changed, *fresh.removed)]
    origins += [added.origin for added in fresh.added_required]
    known = [origin for origin in origins if origin.user_id is not None]
    if not known:
        return None
    return max(known, key=lambda origin: origin.at or _EPOCH).user_id
