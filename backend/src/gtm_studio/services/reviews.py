"""Reviewing a draft: approve it, ask for changes, or reopen an approval (S36, ADR-0010, invariant 4).

Code decides, not a model (invariant 1): ``domain/review.py`` holds the legal moves, and this service holds
the rules around them, in the service layer, not only in the UI. A decision is allowed only when:

- the draft exists (404) and its asset type is still in the catalog (409);
- ``actor`` holds one of the asset's approver roles (``can_approve``: ``admin`` alone is not enough, 403);
- the comment is there when the decision needs one (422);
- the draft is the latest version of its asset (409) and no job for that asset is queued or running (409):
  a person reviews what is there, and a redraft that is on its way would replace it;
- the table has that move from the version's state (409).

Launches are open (ADR-0011), so being on a launch's team is not a condition: any holder of the role may
review. Each decision writes one ``asset_reviews`` row and one audit event in the same transaction. The
comment is stored in the row only, never in the audit details.
"""

from collections.abc import Callable, Collection
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from gtm_studio.domain.asset import AssetVersionView
from gtm_studio.domain.audit import AuditAction
from gtm_studio.domain.catalog import Catalog
from gtm_studio.domain.clock import utcnow
from gtm_studio.domain.errors import ConflictError, InvalidInputError, NotFoundError, NotPermittedError
from gtm_studio.domain.identity import Actor, can_approve
from gtm_studio.domain.review import (
    INITIAL_STATE,
    Decision,
    ReviewerFeedback,
    ReviewRecord,
    ReviewStamp,
    ReviewState,
    apply,
    clean_comment,
)
from gtm_studio.domain.solution import SOLUTION_ENTITY
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.directory import UNKNOWN_USER, labels_for, role_labels_by_key, role_names
from gtm_studio.services.ports import UnitOfWork, UnitOfWorkFactory

_ACTIONS = {
    Decision.APPROVE: AuditAction.ASSET_APPROVED,
    Decision.REQUEST_CHANGES: AuditAction.ASSET_CHANGES_REQUESTED,
    Decision.REOPEN: AuditAction.ASSET_REOPENED,
}
_IN_FLIGHT = frozenset({"queued", "running"})
STALE_NOT_KEPT = "Update or keep the draft before you approve it."
KEEP_HAS_ITS_OWN_ACTION = "Keeping a draft as it is has its own action: use keep, not review."


class StaleCheck(Protocol):
    """What ``ReviewService`` asks before it approves (``FreshnessService`` answers): whether the version is
    stale and has not been kept. A protocol, so this module needn't import the freshness service."""

    def is_stale(self, version_id: str) -> bool: ...


@dataclass(frozen=True)
class Decided:
    """What a decision did: the version's new state and who decided, when."""

    review_id: str
    state: ReviewState
    decided_by_user_id: str
    decided_by_name: str
    decided_at: datetime


@dataclass(frozen=True)
class Reviewer:
    id: str
    display_name: str
    role_labels: tuple[str, ...]


@dataclass(frozen=True)
class ReviewEntry:
    """One decision in an asset's history. ``reviewer`` is a person, shown by name (every decision names the
    person behind it)."""

    record: ReviewRecord
    reviewer: Reviewer


class ReviewService:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        catalog: CatalogService,
        clock: Callable[[], datetime] = utcnow,
        freshness: StaleCheck | None = None,
    ) -> None:
        """``freshness`` (S37) is what stops a stale draft from being approved: every wired-up service passes
        it. Without one the draft is not measured, which is how the S36 tests, written before freshness,
        run."""
        self._uow_factory = uow_factory
        self._catalog = catalog
        self._clock = clock
        self._freshness = freshness

    def decide(
        self, actor: Actor, version_id: str, decision: Decision, comment: str | None = None
    ) -> Decided:
        """Record ``decision`` on a draft version and audit it, in one transaction.

        ``NotFoundError`` for an unknown version or no catalog. ``NotPermittedError`` (403, naming the roles)
        for someone who holds none of the asset's approver roles, an administrator included.
        ``InvalidInputError`` (422) for a missing comment. ``ConflictError`` (409) for a version that is not
        the latest, an asset whose job is queued or running, a move the table lacks, an asset type the
        catalog no longer has, a draft that is stale and has not been kept (approving only), or a clash with
        another reviewer deciding at the same moment. ``keep_current`` is not decided here: it has its own
        action (``FreshnessService.keep_current``), so it is a 422."""
        if decision is Decision.KEEP_CURRENT:
            raise InvalidInputError(KEEP_HAS_ITS_OWN_ACTION)
        catalog = self._catalog.current
        with self._uow_factory() as uow:
            version = uow.assets.get_version(version_id)
            if version is None:
                raise NotFoundError("no such draft")
            key, solution_id = version.asset_type_key, version.solution_id
            if key not in catalog.asset_types:
                raise ConflictError("this asset type is no longer in the catalog, so it can't be reviewed")
            roles = catalog.approver_roles_for(key)
            if not can_approve(actor, roles):
                name = catalog.asset_types[key].spec.name
                raise NotPermittedError(
                    f"Only {role_names(roles, role_labels_by_key(uow))} can review {name}."
                )
            note = clean_comment(decision, comment)
            require_latest_and_idle(uow, version)
            before = uow.reviews.latest_by_version([version.id]).get(version.id)
            state = before.state if before else INITIAL_STATE
            after = apply(state, decision)
            if decision is Decision.APPROVE and self._freshness and self._freshness.is_stale(version.id):
                raise ConflictError(STALE_NOT_KEPT)
            record = uow.reviews.add(version.id, decision, note, actor.id, at=self._clock())
            uow.audit.record(
                actor,
                _ACTIONS[decision],
                SOLUTION_ENTITY,
                solution_id,
                details={
                    "review_id": record.id,
                    "asset_id": version.asset_id,
                    "asset_version_id": version.id,
                    "asset_type_key": key,
                    "version": version.version,
                    "from_state": state.value,
                    "to_state": after.value,
                },
                before={"state": state.value},
                after={"state": after.value},
            )
        return Decided(record.id, after, actor.id, actor.display_name, record.at)

    def history(self, solution_id: str, asset_key: str) -> list[ReviewEntry]:
        """Every decision on every version of the solution's asset, oldest first. Launches are open, so any
        signed-in reader may read it. ``NotFoundError`` for an unknown solution. An asset nobody has
        reviewed has an empty history."""
        with self._uow_factory() as uow:
            if uow.solutions.get(solution_id) is None:
                raise NotFoundError("no such solution")
            records = uow.reviews.history(solution_id, asset_key)
            users = {u.id: u for u in uow.identity.get_users(sorted({r.reviewer_user_id for r in records}))}
            labels = role_labels_by_key(uow)
        entries: list[ReviewEntry] = []
        for record in records:
            user = users.get(record.reviewer_user_id)
            reviewer = (
                Reviewer(user.id, user.display_name, labels_for(user.roles, labels))
                if user is not None
                else Reviewer(record.reviewer_user_id, UNKNOWN_USER, ())
            )
            entries.append(ReviewEntry(record, reviewer))
        return entries


def require_latest_and_idle(uow: UnitOfWork, version: AssetVersionView) -> None:
    """A person decides on what is there: the version must be the asset's newest (409), and no job for the
    asset may be queued or running, because the redraft would replace it (409)."""
    key, solution_id = version.asset_type_key, version.solution_id
    newest = uow.assets.latest_versions([solution_id]).get((solution_id, key))
    if newest is None or newest.version_id != version.id:
        raise ConflictError("this is not the latest draft of the asset: review the newest one")
    job = uow.jobs.latest_by_asset([solution_id]).get((solution_id, key))
    if job is not None and job.status in _IN_FLIGHT:
        raise ConflictError("a new draft of this asset is being made: wait for it to finish")


def review_stamps(uow: UnitOfWork, version_ids: Collection[str]) -> dict[str, ReviewStamp]:
    """The review of each of these versions, by version ID, with the reviewer's name: a version nobody has
    decided on gets the default stamp (``ready_for_review``). A batch read: a fixed number of queries,
    whatever the number of versions."""
    latest = uow.reviews.latest_by_version(version_ids)
    users = {u.id: u for u in uow.identity.get_users(sorted({r.reviewer_user_id for r in latest.values()}))}
    stamps: dict[str, ReviewStamp] = {}
    for version_id in version_ids:
        record = latest.get(version_id)
        if record is None:
            stamps[version_id] = ReviewStamp()
            continue
        user = users.get(record.reviewer_user_id)
        stamps[version_id] = ReviewStamp(
            state=record.state,
            reviewed_by_user_id=record.reviewer_user_id,
            reviewed_by_name=user.display_name if user is not None else UNKNOWN_USER,
            reviewed_at=record.at,
        )
    return stamps


def feedback_for_next_draft(
    uow: UnitOfWork, catalog: Catalog, solution_id: str, asset_key: str
) -> ReviewerFeedback | None:
    """What the writer should read before it drafts the asset again: the comment of a reviewer who asked for
    changes to the newest version. None when the asset has no draft, or its newest version was not sent back
    (an approval, a reopened approval and a draft nobody decided on carry no feedback), so feedback applies
    to exactly one redraft. The role label is the reviewer's approver role for the asset; if they no longer
    hold one the label is "Reviewer"."""
    newest = uow.assets.latest_versions([solution_id]).get((solution_id, asset_key))
    if newest is None:
        return None
    record = uow.reviews.latest_by_version([newest.version_id]).get(newest.version_id)
    if record is None or record.decision is not Decision.REQUEST_CHANGES:
        return None
    reviewer = next(iter(uow.identity.get_users([record.reviewer_user_id])), None)
    approvers: set[str] = (
        set(catalog.approver_roles_for(asset_key)) if asset_key in catalog.asset_types else set()
    )
    held: set[str] = approvers & set(reviewer.roles) if reviewer is not None else set()
    label = role_names(held, role_labels_by_key(uow)) if held else "Reviewer"
    return ReviewerFeedback(label, record.comment, newest.version)
