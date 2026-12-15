"""The audit trail's vocabulary. Pure: no IO, no framework (ADR-0002).

Every state change writes one event, in the same transaction as the change. Events are append-only: the
table rejects UPDATE and DELETE.
"""

import base64
import binascii
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from gtm_studio.domain.errors import InvalidInputError

SYSTEM_ACTOR_DISPLAY = "system"
"""``actor_display`` when no signed-in person caused the event: a background job, or a failed sign-in."""


class AuditAction(StrEnum):
    """What happened, as ``<area>.<verb>`` (lowercase, snake_case verb). Each step adds the actions of the
    state changes it introduces, for example ``catalog.reloaded`` or ``asset.approved``. The stored value
    is the plain string, so renaming a member's *name* is safe and changing its value is not."""

    AUTH_LOGIN = "auth.login"
    AUTH_LOGOUT = "auth.logout"
    # Someone named an existing user who may not sign in, e.g. an inactive one (no actor). A sign-in that
    # names nobody is only logged: the endpoints are open, and this table can't be pruned (ADR-0006).
    AUTH_LOGIN_DENIED = "auth.login_denied"
    # Written by the identity provider's sign-in or `gtm seed dev-users` (no actor; the entity is the user).
    USER_PROVISIONED = "user.provisioned"  # first sign-in through OIDC created the user
    USER_UPDATED = "user.updated"  # the IdP or the seed file changed the user's profile
    USER_ROLES_SYNCED = "user.roles_synced"  # the IdP's groups changed the user's role grants
    USER_SEEDED = "user.seeded"  # `gtm seed dev-users` created the user
    USER_ROLES_SET = "user.roles_set"  # `gtm seed dev-users` changed the user's role grants
    # The catalog (entity "catalog"). `actor` is the admin who asked, or None at start-up.
    CATALOG_RELOADED = "catalog.reloaded"  # an admin reloaded it and the new files were taken
    CATALOG_RELOAD_REJECTED = "catalog.reload_rejected"  # the new files had errors: the old catalog stays
    CATALOG_ROLES_SYNCED = "catalog.roles_synced"  # the roles table was brought in line with the catalog
    # A solution and its context (entity "solution", entity_id the solution's ID, so one query lists its
    # whole history). Details hold IDs, keys and hashes, never note or document text.
    SOLUTION_CREATED = "solution.created"
    SOLUTION_TIER_SET = "solution.tier_set"  # details: old_tier_key, new_tier_key
    # S32b: a person opts into an optional asset or out of it (details: asset_key, opted_in, tier_key). It
    # changes the plan someone reads and starts nothing.
    SOLUTION_OPTIONAL_ASSET_SET = "solution.optional_asset_set"
    CONTEXT_NOTE_ADDED = "context.note_added"
    CONTEXT_SOURCE_REMOVED = (
        "context.source_removed"  # a soft removal: the source's facts leave the next snapshot
    )
    CONTEXT_SNAPSHOT_BUILT = (
        "context.snapshot_built"  # only when the content was new (building is idempotent)
    )
    # details: source_id, seq, sha256, size, chunks. Never the file's name or text. Not written when the
    # same bytes were already added to the solution.
    CONTEXT_DOCUMENT_ADDED = "context.document_added"
    # The shared competitor profile was copied into a solution as a new source (entity "solution"). Written
    # when the profile's facts differ from the ones the solution holds. details: source_id, seq,
    # replaced_source_id, fact_count, catalog_version_hash. Never a competitor's text.
    CONTEXT_PROFILE_SYNCED = "context.profile_synced"
    # A person uploaded an Aha! export for a preview (entity "aha_upload", entity_id the upload's ID).
    # details: blob_key, size. Never the file's name or a cell's text. Written the first time that person
    # uploads those bytes: previewing the same file again (another row, another sheet) changes nothing.
    IMPORT_AHA_UPLOADED = "import.aha_uploaded"
    # One row of an Aha! export became facts (entity "solution"). details: source_id, seq, sheet, row_index,
    # added, changed, unchanged, created_solution. Never a cell's text. Not written when every value was
    # already there.
    IMPORT_AHA_ROW_IMPORTED = "import.aha_row_imported"
    # One launch-grouped import (S17b; entity "aha_upload", entity_id the upload's ID). details: blob_key,
    # sheet and counts only (rows, launches and solutions created, solutions updated, moved, tiers set,
    # skipped). Never a cell's text. The per-solution events (`import.aha_row_imported`, `solution.created`,
    # `solution.tier_set`, `solution.moved`, `launch.*`) are written in the same transaction.
    IMPORT_LAUNCH_ROWS = "import.launch_rows"
    # The writer stored a new draft version (entity "solution"). details: asset and version IDs, the version
    # number, snapshot, llm call, token counts and check counts. Never the draft's text.
    ASSET_DRAFT_GENERATED = "asset.draft_generated"
    # A reviewer decided on one draft version (S36; entity "solution", entity_id the solution's ID, so one
    # query lists its whole history). details: review_id, asset_id, asset_version_id, asset_type_key, version,
    # from_state, to_state. Never the comment: that is stored in `asset_reviews` only.
    ASSET_APPROVED = "asset.approved"
    ASSET_CHANGES_REQUESTED = "asset.changes_requested"
    ASSET_REOPENED = "asset.reopened"
    # Freshness actions on one stale draft version (S37; entity "solution", entity_id the solution's ID).
    # `asset.kept_current`: an approver accepted the draft against today's facts (details: review_id, asset
    # and version IDs, the baseline snapshot, the fingerprint it accepted and the severity).
    # `asset.update_deferred`: a member chose to wait (details: deferral_id, asset and version IDs, the
    # fingerprint, the severity). Never the reason: it is stored in `asset_reviews` / `asset_deferrals` only.
    ASSET_KEPT_CURRENT = "asset.kept_current"
    ASSET_UPDATE_DEFERRED = "asset.update_deferred"
    # A person asked for drafts (entity "solution"), the explicit action that starts generation (invariant 2).
    # `job.enqueued` is one event per new job (details: job_id, asset_key, snapshot, catalog hash, tier);
    # `generation.requested` is one event per request that queued anything (details: job_ids, asset_keys,
    # hashes, counts). IDs, keys, hashes and counts only. Asking again for work already queued writes neither.
    JOB_ENQUEUED = "job.enqueued"
    GENERATION_REQUESTED = "generation.requested"
    # A person asked for the missing drafts of a whole launch, or of some of its solutions and assets (S32c;
    # entity "launch", entity_id the launch's ID). details: scope, counts of solutions, jobs and skipped
    # solutions, and whether the request named solutions or assets. Never a name. The per-solution
    # `job.enqueued` and `generation.requested` events are written by the same request. A dry run and a
    # request that queues nothing write none of them.
    GENERATION_REQUESTED_FOR_LAUNCH = "generation.requested_for_launch"
    # Launches (S16b, ADR-0010; entity "launch", entity_id the launch's ID). Details hold IDs, role keys and
    # names a person typed (a launch name, an Aha! value), never anything from a document. A change that
    # leaves things as they were (archiving an archived launch, adding an alias it has) writes nothing.
    LAUNCH_CREATED = "launch.created"  # details: name, target_date (the creator becomes its owner)
    LAUNCH_RENAMED = "launch.renamed"
    LAUNCH_ARCHIVED = "launch.archived"
    # details: user_id, role, previous_role (None for a new member; adding someone who is already a member
    # with another role changes it and is this event too).
    LAUNCH_MEMBER_ADDED = "launch.member_added"
    LAUNCH_MEMBER_REMOVED = "launch.member_removed"  # details: user_id, role
    LAUNCH_ALIAS_ADDED = "launch.alias_added"  # details: alias_id, aha_value
    LAUNCH_ALIAS_REMOVED = "launch.alias_removed"
    # A solution moved into a launch, out of one, or between two (entity "solution"). details:
    # from_launch_id, to_launch_id (None is "no launch").
    SOLUTION_MOVED = "solution.moved"
    # A solution made by hand took the Aha! Solution ID and reference # of an imported row, a choice a person
    # makes explicitly (entity "solution"). details: the two identifiers (they are Aha! record numbers).
    SOLUTION_AHA_LINKED = "solution.aha_linked"


def canonical_hash(obj: Any) -> str:
    """sha256 (hex) of ``obj`` as canonical JSON: sorted keys, compact separators, UTF-8.

    Equal data gives an equal hash whatever the key order. Only plain JSON values are accepted (dict,
    list, str, int, float, bool, None): anything else raises ``TypeError`` rather than being stringified,
    because a stringified set or datetime would hash differently from run to run. Convert first, for
    example ``model.model_dump(mode="json")``.
    """
    text = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class AuditEventView:
    """A stored audit event, as the activity API shows it."""

    id: str
    occurred_at: datetime
    actor_user_id: str | None
    actor_display: str
    action: str
    entity_type: str
    entity_id: str
    request_id: str | None
    ip: str | None
    user_agent: str | None
    details: dict[str, Any]
    before_hash: str | None
    after_hash: str | None


@dataclass(frozen=True)
class AuditFilters:
    """Narrow an audit query. Every field that is set must match; ``action_prefix`` matches the start of
    the action (``asset.`` finds every asset action)."""

    actor_id: str | None = None
    entity_type: str | None = None
    entity_id: str | None = None
    action_prefix: str | None = None
    # Match an event that names one of these entities: ``(entity_type, entity_ids)`` pairs, any of which may
    # match (S32c: a launch's own events and the events of its solutions). Empty means no such filter.
    any_of: tuple[tuple[str, tuple[str, ...]], ...] = ()


class InvalidCursorError(InvalidInputError):
    """The cursor is not one this API issued (422)."""

    def __init__(self, detail: str = "invalid cursor") -> None:
        super().__init__(detail)


def encode_cursor(occurred_at: datetime, event_id: str) -> str:
    """The opaque position after an event: URL-safe base64 of ``<occurred_at ISO>|<id>``."""
    raw = f"{occurred_at.isoformat()}|{event_id}"
    return base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii")


def decode_cursor(cursor: str) -> tuple[datetime, str]:
    """Inverse of ``encode_cursor``. Raises ``InvalidCursorError`` for anything else, including a naive
    timestamp (stored times are always timezone-aware)."""
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
        stamp, separator, event_id = raw.partition("|")
        if not separator or not event_id:
            raise ValueError("no separator")
        occurred_at = datetime.fromisoformat(stamp)
    except (ValueError, binascii.Error) as exc:  # UnicodeError is a ValueError
        raise InvalidCursorError("invalid cursor") from exc
    if occurred_at.tzinfo is None:
        raise InvalidCursorError("invalid cursor")
    return occurred_at, event_id
