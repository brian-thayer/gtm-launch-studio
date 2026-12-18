"""Ports: the interfaces services depend on. ``db`` and ``adapters`` implement them.

Services never import ``gtm_studio.db`` (the layers contract forbids an upward import), so nothing in
this file may mention SQLAlchemy. Repository ports return domain values, never ORM objects.
"""

from collections.abc import Callable, Collection, Sequence
from datetime import date, datetime
from types import TracebackType
from typing import Any, Protocol, Self

from gtm_studio.domain.aha import AhaUpload, SheetTable
from gtm_studio.domain.asset import Asset, AssetVersionView, NewAssetVersion
from gtm_studio.domain.audit import AuditEventView, AuditFilters
from gtm_studio.domain.catalog import Catalog, Issue
from gtm_studio.domain.catalog_rules import SERVED_SUFFIXES
from gtm_studio.domain.changes import FactStep, ImportEntry, ImportRecord, ImportSolutionRow, LastImport
from gtm_studio.domain.documents import BlobRef, ExtractedDocument
from gtm_studio.domain.freshness import DeferralRecord, FactRemoval
from gtm_studio.domain.identity import Actor, RoleRecord, RoleSource, UserRecord
from gtm_studio.domain.jobs import JobView, NewJob
from gtm_studio.domain.launch import Launch, LaunchAlias, LaunchMember, MemberRole
from gtm_studio.domain.llm import GenerationRequest, LlmCallInfo, LlmCallRecord, LLMResult
from gtm_studio.domain.pagination import Page
from gtm_studio.domain.readiness import VersionInfo
from gtm_studio.domain.review import Decision, ReviewRecord
from gtm_studio.domain.solution import (
    ContextSource,
    ContextSourceKind,
    FactVersion,
    FactView,
    Snapshot,
    Solution,
)
from gtm_studio.domain.workers import WorkerBeat, WorkerProvider


class IdentityRepository(Protocol):
    """Users, roles and role grants. A user's ``roles`` are only the roles that are still active."""

    def get_user(self, user_id: str) -> UserRecord | None: ...

    def get_users(self, user_ids: Collection[str]) -> list[UserRecord]:
        """The users that exist among ``user_ids``, active or not, ordered by ID (an unknown ID is left out).
        A batch read: the same number of queries for one ID or for hundreds."""
        ...

    def get_user_by_email(self, email: str) -> UserRecord | None: ...

    def get_user_by_subject(self, provider: str, subject: str) -> UserRecord | None: ...

    def list_active_users(self) -> list[UserRecord]:
        """Active users, ordered by email."""
        ...

    def search_active_users(self, query: str, *, by_email: bool, limit: int) -> list[UserRecord]:
        """Active users whose display name contains ``query`` (any letter case; ``%`` and ``_`` are plain
        characters), and with ``by_email`` whose email does too. An empty ``query`` matches everyone. Ordered
        by display name then ID, at most ``limit``."""
        ...

    def upsert_user(self, user: UserRecord) -> None:
        """Create the user, or overwrite the one with the same ID. Does not touch roles or last login."""
        ...

    def ensure_role(self, key: str, label: str, source: RoleSource, *, active: bool = True) -> bool:
        """Create the role if it doesn't exist. True when it was created. An existing role is left as it
        is, whatever ``active`` says."""
        ...

    def list_roles(self) -> list[RoleRecord]:
        """Every role, active or not, ordered by key."""
        ...

    def put_role(self, key: str, label: str, *, source: RoleSource, active: bool) -> bool:
        """Create the role, or **overwrite** an existing one's label, source and active flag (unlike
        ``ensure_role``). True when anything changed."""
        ...

    def set_roles(
        self, user_id: str, role_keys: Collection[str], *, source: RoleSource, granted_by: str | None = None
    ) -> tuple[frozenset[str], frozenset[str]]:
        """Make the user hold exactly these roles. Every role must exist. Grants that stay keep their
        original ``granted_at``. Returns ``(added, removed)``."""
        ...

    def sync_source_roles(
        self, user_id: str, role_keys: Collection[str], *, source: RoleSource
    ) -> tuple[frozenset[str], frozenset[str]]:
        """Make the grants that came from ``source`` match ``role_keys``, and leave every other grant
        alone. A role the user already holds from another source is not granted a second time (so it also
        stays when ``source`` stops asking for it). Every role must exist. Returns ``(added, removed)``."""
        ...

    def set_last_login(self, user_id: str, at: datetime) -> None: ...


class CatalogSource(Protocol):
    """Where the catalog's files are. ``catalog/source.py`` reads a folder; a test can answer from memory."""

    def present(self) -> bool:
        """Whether anyone has started a catalog here (the folder has a ``lifecycle.yaml``)."""
        ...

    def check(self) -> tuple[Catalog | None, list[Issue]]:
        """Read and validate it. ``(None, [an error naming the file])`` when it can't be loaded at all;
        otherwise the catalog (even with errors) and every error and warning."""
        ...

    def todo_count(self) -> int:
        """How many ``TODO(confirm)`` markers the loaded files hold: questions for a person, never errors."""
        ...

    def read_asset(self, relative: str, suffixes: tuple[str, ...] = SERVED_SUFFIXES) -> bytes | None:
        """The bytes of a logo, icon or template file named in ``brand/visual.yaml`` (a path relative to the
        catalog folder, ending in one of ``suffixes``), or None when it is missing or the path would leave the
        folder (ADR-0008)."""
        ...


class AuditLog(Protocol):
    """The append-only trail of who did what (invariant 3)."""

    def record(
        self,
        actor: Actor | None,
        action: str,
        entity_type: str,
        entity_id: str,
        *,
        details: dict[str, Any] | None = None,
        before: Any = None,
        after: Any = None,
    ) -> None:
        """Add an event to the **caller's transaction**: it commits or rolls back together with the change
        it describes, and is never committed on its own. ``actor`` is None when no signed-in person caused
        it. ``before`` and ``after`` are the entity's state, stored only as hashes (``canonical_hash``), so
        pass plain JSON values. ``details`` is stored as is: never put document text, prompts or secrets
        in it.
        """
        ...

    def query(self, filters: AuditFilters, cursor: str | None, limit: int) -> Page[AuditEventView]:
        """Events newest first. ``cursor`` is a ``next_cursor`` from the previous page (None for the first);
        a cursor that isn't one raises ``InvalidCursorError``."""
        ...


class LLMClient(Protocol):
    """Asks a model for a structured answer (``adapters/llm``: ``MockLLM`` now, Bedrock in S29)."""

    def generate(self, request: GenerationRequest) -> LLMResult:
        """Answer ``request``, with ``parsed`` an instance of ``request.output_model``. Raises an
        ``LLMError`` subclass when the model refuses, the answer is cut off or the provider fails: never an
        SDK's own exception. Not transactional: callers hold no open unit of work while it runs."""
        ...


class LlmCallRepository(Protocol):
    """The ``llm_calls`` log: one row per call, token counts only. Append-only by convention."""

    def record(self, call: LlmCallRecord) -> str:
        """Add a row to the **caller's transaction** and return its ID. Never the prompt or the answer."""
        ...

    def describe(self, call_ids: Collection[str]) -> dict[str, LlmCallInfo]:
        """The model and prompt hash of each call that exists, by ID (an unknown ID is left out)."""
        ...


class WorkerHeartbeatRepository(Protocol):
    """The workers' own reports (``worker_heartbeats``, S46e). Operational, so none of it is audited."""

    def beat(
        self,
        worker_id: str,
        provider: WorkerProvider,
        model_label: str | None,
        *,
        started_at: datetime,
        at: datetime,
    ) -> None:
        """Write the worker's row, or refresh it: provider, label and ``last_seen_at`` follow the latest beat,
        ``started_at`` is kept from the first."""
        ...

    def all(self) -> list[WorkerBeat]:
        """Every row, newest report first."""
        ...

    def remove(self, worker_id: str) -> None:
        """Delete the worker's row (a clean stop). An unknown ID is nothing."""
        ...

    def prune_before(self, cutoff: datetime) -> int:
        """Delete the rows last seen before ``cutoff`` (a killed worker's leftovers) and say how many."""
        ...


class BlobStore(Protocol):
    """Stores uploaded files by content (``adapters/storage``). A key is derived from the bytes, so storing
    the same bytes twice is one file. Never given an uploaded file's own name."""

    def put(self, data: bytes, *, suffix: str = "") -> BlobRef:
        """Store ``data``. ``suffix`` is an extension such as ``.pdf`` (``InvalidInputError`` for anything
        else). Storing bytes that are already there changes nothing."""
        ...

    def get(self, key: str) -> bytes:
        """``InvalidInputError`` for a key this store did not issue, ``NotFoundError`` when it is gone."""
        ...

    def exists(self, key: str) -> bool: ...


class DocumentExtractor(Protocol):
    """Reads an uploaded file into heading chunks (``adapters/docs``). The file is untrusted: a reader
    never executes anything in it and enforces the size, text, chunk and time limits."""

    def extract(self, filename: str, data: bytes) -> ExtractedDocument:
        """``InvalidInputError`` (with a message that never quotes the file) for a type it doesn't read,
        content that isn't what the extension says, a file over a limit, or an empty document.
        ``filename`` only picks the reader and the title; it is never a path."""
        ...


class AhaTableReader(Protocol):
    """Reads an uploaded Aha! export into tables (``adapters/aha``). The file is untrusted: a reader never
    evaluates a formula or runs anything in it, and enforces the size, sheet, row and column limits."""

    def read(self, filename: str, data: bytes) -> list[SheetTable]:
        """One table per sheet that has data (a CSV is one table). ``PayloadTooLargeError`` for a file over
        the size limit, ``InvalidInputError`` (with a message that never quotes the file) for a type it
        doesn't read, content that isn't what the extension says, a file over another limit, or no data.
        ``filename`` only picks the reader; it is never a path."""
        ...


class AhaUploadRepository(Protocol):
    """Who uploaded which export, so only they can import from it. Flushes and never commits."""

    def record(
        self, user_id: str, blob_key: str, filename: str, size: int, *, at: datetime
    ) -> tuple[AhaUpload, bool]:
        """Remember the upload: ``(the record, whether it is new)``. The same person uploading the same
        bytes again returns the first record and False."""
        ...

    def get(self, user_id: str, blob_key: str) -> AhaUpload | None:
        """The upload, only for the person who made it; None for anyone else or an unknown key."""
        ...


class AhaImportRepository(Protocol):
    """Import records (S17c). Flushes and never commits. Nothing is edited after the import's transaction
    commits; ``set_summary`` is for the transaction that created the record."""

    def create(self, upload_id: str, sheet: str, user_id: str, *, at: datetime) -> ImportRecord:
        """A new import record with an empty summary."""
        ...

    def set_summary(self, import_id: str, summary: dict[str, int]) -> None: ...

    def add_solutions(self, import_id: str, rows: Sequence[ImportSolutionRow]) -> None:
        """One row for each solution the import handled (a solution at most once per import)."""
        ...

    def get(self, import_id: str) -> ImportRecord | None: ...

    def for_launch(self, launch_id: str) -> list[ImportEntry]:
        """Every import that put a solution in the launch, kept it there, or took one out, newest first (ties
        by ID). Each entry holds only the rows that concern this launch."""
        ...

    def solution_rows(self, import_id: str, launch_id: str | None = None) -> list[ImportSolutionRow]:
        """The import's per-solution rows, ordered by solution ID; with ``launch_id`` only those that
        put a solution in the launch or took one out of it."""
        ...

    def fact_steps(self, import_id: str, solution_ids: Collection[str]) -> list[FactStep]:
        """Each fact version the import wrote for these solutions, with the version before it."""
        ...

    def last_for(self, solution_ids: Collection[str]) -> dict[str, LastImport]:
        """For each solution an import handled, the newest such import. Solutions no import handled are
        absent. A batch read: one query per chunk of IDs, not one per solution."""
        ...


class SolutionRepository(Protocol):
    """Solutions. Flushes and never commits; the unit of work does."""

    def create(
        self,
        name: str,
        description: str | None,
        created_by_user_id: str,
        *,
        at: datetime,
        launch_id: str | None = None,
        aha_solution_id: str | None = None,
        aha_reference: str | None = None,
    ) -> Solution:
        """``ConflictError`` when another solution already holds the Aha! Solution ID or reference #."""
        ...

    def get(self, solution_id: str) -> Solution | None: ...

    def get_many(self, solution_ids: Collection[str]) -> dict[str, Solution]:
        """The solutions that exist, by ID. An unknown ID is absent."""
        ...

    def find_by_aha(self, solution_ids: Collection[str], references: Collection[str]) -> list[Solution]:
        """Every solution that holds one of these Aha! Solution IDs or one of these reference #s (an ID and
        a reference may point at different solutions), ordered by ID."""
        ...

    def set_aha_ids(
        self, solution_id: str, aha_solution_id: str, aha_reference: str, *, at: datetime
    ) -> Solution:
        """Store the Aha! identifiers (a first link, or a changed reference #). The solution must exist.
        ``ConflictError`` when another solution holds either value."""
        ...

    def list_all(self) -> list[Solution]:
        """Newest first (ties by ID)."""
        ...

    def list_for_launches(self, launch_ids: Collection[str]) -> list[Solution]:
        """Every solution that belongs to one of these launches, newest first (ties by ID). A batch read: one
        query per chunk of IDs."""
        ...

    def opted_in_assets_many(self, solution_ids: Collection[str]) -> dict[str, frozenset[str]]:
        """``opted_in_assets`` for many solutions at once; a solution with none is absent."""
        ...

    def set_launch(self, solution_id: str, launch_id: str | None, *, at: datetime) -> Solution:
        """Put the solution in a launch, or in none (``None``). The solution and the launch must exist."""
        ...

    def set_tier(self, solution_id: str, tier_key: str, set_by_user_id: str, *, at: datetime) -> Solution:
        """Store the tier and who set it and when. The solution must exist."""
        ...

    def opted_in_assets(self, solution_id: str) -> list[str]:
        """The optional assets a person has opted into for the solution, by key. A key the solution's tier no
        longer lists as optional stays here and is ignored by the planner."""
        ...

    def set_optional_asset(
        self, solution_id: str, asset_key: str, opted_in: bool, set_by_user_id: str, *, at: datetime
    ) -> None:
        """Opt into an optional asset or out of it, and keep who chose last and when. The solution must
        exist. A solution has one row per asset: flipping it does not add another."""
        ...


class LaunchRepository(Protocol):
    """Launches, their members and their Aha! name aliases (S16b). Flushes and never commits."""

    def create(
        self,
        name: str,
        description: str | None,
        target_date: date | None,
        created_by_user_id: str,
        *,
        at: datetime,
    ) -> Launch: ...

    def get(self, launch_id: str) -> Launch | None: ...

    def list_all(self, *, include_archived: bool = False) -> list[Launch]:
        """Newest first (ties by ID). Archived launches only when asked for."""
        ...

    def rename(self, launch_id: str, name: str, *, at: datetime) -> Launch: ...

    def archive(self, launch_id: str, archived_by_user_id: str, *, at: datetime) -> Launch: ...

    def members(self, launch_id: str) -> list[LaunchMember]:
        """Owners first, then members, each by when they joined (ties by user ID)."""
        ...

    def put_member(
        self, launch_id: str, user_id: str, role: MemberRole, added_by_user_id: str, *, at: datetime
    ) -> LaunchMember:
        """Add the user to the launch, or change the role of one who is already a member."""
        ...

    def remove_member(self, launch_id: str, user_id: str) -> None: ...

    def aliases(self, launch_id: str) -> list[LaunchAlias]:
        """By saved value, then ID."""
        ...

    def all_aliases(self) -> list[LaunchAlias]: ...

    def find_alias(self, normalized: str) -> LaunchAlias | None:
        """The alias of any launch with this normalised value."""
        ...

    def get_alias(self, launch_id: str, alias_id: str) -> LaunchAlias | None:
        """None when it doesn't exist or belongs to another launch."""
        ...

    def add_alias(
        self,
        launch_id: str,
        aha_value: str,
        normalized: str,
        created_by_user_id: str,
        *,
        at: datetime,
    ) -> LaunchAlias:
        """``ConflictError`` when another alias has this normalised value (two requests met on it)."""
        ...

    def remove_alias(self, alias_id: str) -> None: ...


class ContextRepository(Protocol):
    """Sources, facts, versions and snapshots. Flushes and never commits; the unit of work does.

    A fact's **current version** is the highest ``version`` whose source is not removed. Nothing is ever
    deleted: removing a source only hides what it supplied from ``current_facts`` and from later snapshots.
    """

    def add_source(
        self,
        solution_id: str,
        kind: ContextSourceKind,
        label: str,
        created_by_user_id: str | None,
        *,
        at: datetime,
        blob_key: str | None = None,
        meta: dict[str, Any] | None = None,
        import_id: str | None = None,
    ) -> ContextSource:
        """Add a source. Its ``seq`` is one more than the highest the solution has ever used, removed
        sources included, so a number is never reused. ``None`` for the creator is the system.
        ``import_id`` is the Aha! import that wrote it."""
        ...

    def get_source(self, solution_id: str, source_id: str) -> ContextSource | None:
        """The source, removed or not; None when it doesn't exist or belongs to another solution."""
        ...

    def find_live_source_by_blob(self, solution_id: str, blob_key: str) -> ContextSource | None:
        """The solution's source that holds this stored file and has not been removed (the lowest ``seq``
        if there are several); None otherwise. How a file added twice is recognised."""
        ...

    def find_live_source_by_kind(self, solution_id: str, kind: ContextSourceKind) -> ContextSource | None:
        """The solution's newest source of this kind that has not been removed; None when there is none."""
        ...

    def mark_source_removed(
        self, source_id: str, removed_by_user_id: str | None, *, at: datetime
    ) -> None: ...

    def add_fact_version(
        self,
        solution_id: str,
        keypath: str,
        *,
        source_id: str,
        label: str,
        value: str,
        context_key: str | None = None,
        confirmed: bool = True,
    ) -> tuple[FactVersion, bool]:
        """Create the fact on first use, then add version n+1, unless the fact's current version already
        has this value's hash. Returns ``(the version now current, whether a row was added)``. The source
        must belong to the solution."""
        ...

    def retire_fact(self, solution_id: str, keypath: str, *, source_id: str) -> FactVersion | None:
        """Write a tombstone, version n+1 with an empty value and ``retired`` set, for a fact a reader sees
        now. None, and nothing written, when there is no such fact or its current version already is a
        tombstone. The earlier versions stay readable. The source must belong to the solution."""
        ...

    def current_facts(self, solution_id: str) -> list[FactView]:
        """Each fact at its current version, ordered by source ``seq`` then keypath. A fact whose sources
        are all removed is left out, and so is one whose current version is a tombstone."""
        ...

    def tagged_facts(self, solution_ids: Collection[str]) -> dict[str, list[FactView]]:
        """For each solution, the facts that ``current_facts`` returns whose current version carries a context
        key, leaving out the shared profile's (what the plan's triggers read, see ``plan_choices``). A
        solution with none is absent. A batch read: one query per chunk of IDs, and no value is loaded for a
        fact with no key."""
        ...

    def current_facts_many(self, solution_ids: Collection[str]) -> dict[str, list[FactView]]:
        """``current_facts`` for many solutions at once, **stored facts only** (no profile overlay): each fact
        at its current version, with who supplied it and when. A solution with none is absent. A batch read:
        one query per chunk of IDs."""
        ...

    def snapshot_facts_many(self, snapshot_ids: Collection[str]) -> dict[str, list[FactView]]:
        """``snapshot_facts`` for many snapshots at once. A snapshot with no facts is absent. A batch read."""
        ...

    def removals(
        self, solution_ids: Collection[str], keypaths: Collection[str]
    ) -> dict[tuple[str, str], FactRemoval]:
        """How each of these facts, by ``(solution_id, keypath)``, left the context: retired by an import (the
        tombstone), or every source that supplied it removed (who and when). A fact that is still current is
        absent. Meant for the few cited facts a measure found missing, not for every fact."""
        ...

    def get_snapshot(self, snapshot_id: str) -> Snapshot | None: ...

    def find_snapshot(self, solution_id: str, content_hash: str) -> Snapshot | None: ...

    def create_snapshot(self, solution_id: str, content_hash: str, facts: Sequence[FactView]) -> Snapshot:
        """Freeze exactly these fact versions. Written once, never changed."""
        ...

    def snapshot_facts(self, snapshot_id: str) -> list[FactView]:
        """What the snapshot froze, in ``current_facts`` order, whether or not the sources are still live."""
        ...


class AssetRepository(Protocol):
    """Assets and their append-only draft versions (S34). Flushes and never commits."""

    def get_or_create(self, solution_id: str, asset_type_key: str, *, at: datetime) -> Asset:
        """The solution's asset of this type, created on first use."""
        ...

    def add_version(self, asset: Asset, new: NewAssetVersion, *, at: datetime) -> AssetVersionView:
        """Store ``new`` as version n+1 of ``asset``. Earlier versions are never changed."""
        ...

    def list_versions(self, solution_id: str) -> list[AssetVersionView]:
        """Every version of every asset of the solution, by asset type key then version."""
        ...

    def drafted_asset_keys(self, solution_id: str) -> set[str]:
        """The asset type keys the solution has a draft of, whatever tier each was written for."""
        ...

    def latest_versions(self, solution_ids: Collection[str]) -> dict[tuple[str, str], VersionInfo]:
        """The newest version of each asset of these solutions, by ``(solution_id, asset_type_key)``, with
        no content. An asset with no version is absent. A batch read: one query per chunk of IDs."""
        ...

    def get_version(self, version_id: str) -> AssetVersionView | None:
        """One version by its ID, or ``None``."""
        ...


class ReviewRepository(Protocol):
    """The append-only record of review decisions on draft versions (S36). Flushes and never commits."""

    def add(
        self,
        version_id: str,
        decision: Decision,
        comment: str,
        reviewer_user_id: str,
        *,
        at: datetime,
        baseline_snapshot_id: str | None = None,
        baseline_tier_key: str | None = None,
    ) -> ReviewRecord:
        """Store the version's next decision (the two ``baseline_*`` values are for a ``keep_current``). Two
        writers deciding on one version at once are a ``ConflictError`` for the second (retry)."""
        ...

    def latest_by_version(self, version_ids: Collection[str]) -> dict[str, ReviewRecord]:
        """The newest **state** decision of each of these versions (approve, request changes, reopen: not a
        keep), by version ID. A version nobody has decided on is absent (it is ``ready_for_review``). A batch
        read: one query per chunk of IDs."""
        ...

    def latest_keeps(self, version_ids: Collection[str]) -> dict[str, ReviewRecord]:
        """The newest ``keep_current`` of each of these versions, with the baseline snapshot it recorded. A
        version nobody kept is absent. A batch read."""
        ...

    def history(self, solution_id: str, asset_key: str) -> list[ReviewRecord]:
        """Every decision on every version of the solution's asset, by version then ``seq``."""
        ...


class DeferralRepository(Protocol):
    """The append-only record of "wait on this stale draft" (S37). Flushes and never commits."""

    def add(
        self, version_id: str, fingerprint: str, reason: str, user_id: str, *, at: datetime
    ) -> DeferralRecord:
        """Store the version's next deferral. Two people deferring one version at once are a
        ``ConflictError`` for the second."""
        ...

    def latest_by_version(self, version_ids: Collection[str]) -> dict[str, DeferralRecord]:
        """The newest deferral of each of these versions. A version nobody deferred is absent. A batch
        read."""
        ...

    def history(self, version_id: str) -> list[DeferralRecord]:
        """Every deferral of the version, oldest first."""
        ...


class JobRepository(Protocol):
    """The job queue (S32, ADR-0004). Flushes and never commits; the unit of work does."""

    def add(self, new: NewJob, *, at: datetime) -> JobView:
        """Queue a job. A duplicate idempotency key, or SQLite's write lock held past its timeout, is a
        ``ConflictError`` (retry)."""
        ...

    def get(self, job_id: str) -> JobView | None: ...

    def find_by_key(self, key: str) -> JobView | None: ...

    def count_regenerations(self, base_key: str) -> int:
        """How many jobs carry a regenerate suffix of ``base_key`` (``<base_key>:r<n>``)."""
        ...

    def list_for_solution(self, solution_id: str) -> list[JobView]:
        """Every job of the solution, newest first."""
        ...

    def latest_by_asset(self, solution_ids: Collection[str]) -> dict[tuple[str, str], JobView]:
        """The newest job of each asset of these solutions, by ``(solution_id, asset_key)``: what
        ``list_for_solution`` followed by "first per asset" gives, for many solutions at once. A batch read:
        one query per chunk of IDs."""
        ...

    def claim_next(self, *, at: datetime) -> JobView | None:
        """Atomically move the oldest queued job to ``running`` and return it; None when there is none or
        another worker won it. Must be the first statement of its unit of work."""
        ...

    def mark_succeeded(self, job_id: str, progress: dict[str, Any], *, at: datetime) -> None:
        """Finish a running job. A job that is no longer running is left as it is."""
        ...

    def mark_failed(self, job_id: str, error: str, *, at: datetime) -> None:
        """Fail a running job with a plain message (never prompt or draft text)."""
        ...

    def fail_stale_running(self, error: str, *, at: datetime) -> int:
        """Fail every job still ``running``: its worker is gone. Returns how many."""
        ...


class UnitOfWork(Protocol):
    """One transaction. Entering it opens the work, leaving it cleanly commits, and leaving it with an
    exception rolls back. Repository ports are attached to it as attributes."""

    @property
    def identity(self) -> IdentityRepository: ...

    @property
    def audit(self) -> AuditLog: ...

    @property
    def llm_calls(self) -> LlmCallRepository: ...

    @property
    def solutions(self) -> SolutionRepository: ...

    @property
    def launches(self) -> LaunchRepository: ...

    @property
    def context(self) -> ContextRepository: ...

    @property
    def aha_uploads(self) -> AhaUploadRepository: ...

    @property
    def aha_imports(self) -> AhaImportRepository: ...

    @property
    def assets(self) -> AssetRepository: ...

    @property
    def reviews(self) -> ReviewRepository: ...

    @property
    def deferrals(self) -> DeferralRepository: ...

    @property
    def jobs(self) -> JobRepository: ...

    @property
    def workers(self) -> WorkerHeartbeatRepository: ...

    def __enter__(self) -> Self: ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
        /,
    ) -> None: ...


UnitOfWorkFactory = Callable[[], UnitOfWork]

SlideCounter = Callable[[str, dict[str, Any]], int | None]
"""How many slides a draft renders to as a PPTX, from its family and stored content (S40b); None when
the family has no PPTX renderer. Only the renderer knows (a long section continues on another slide), so
it is built in ``render`` and handed to the generation service."""
