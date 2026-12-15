"""A solution's context: notes and documents in, sources out, the current facts, and frozen snapshots
(ADR-0003, ADR-0007).

Every state change is audited in the unit of work that makes it. The audit ``details`` hold IDs, sequence
numbers and hashes, never a note's or document's text, title or file name.

**The shared competitor profile** (S13c, ADR-0009) is part of a solution's context only when its plan needs
it (``profile_applies``). ``current_facts`` and ``current_snapshot_hash`` then count its facts as if they were
stored, without writing anything, so a change to the profile shows as changed context at once. Building a
snapshot stores them (``_sync_profile``) in a ``profile`` source, because a snapshot freezes stored fact
versions. Both views give the same ``snapshot_hash``.
"""

from collections.abc import Callable, Collection
from datetime import datetime

from gtm_studio.domain.audit import AuditAction
from gtm_studio.domain.catalog import Catalog
from gtm_studio.domain.clock import utcnow
from gtm_studio.domain.competitors import ProfileFact
from gtm_studio.domain.documents import DocumentAdded, DocumentLimits, display_file_name, file_suffix
from gtm_studio.domain.errors import InvalidInputError, NotFoundError, PayloadTooLargeError
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.planner import PlanChoices, profile_applies, true_context_keys
from gtm_studio.domain.solution import (
    LABEL_MAX_CHARS,
    NOTE_MAX_CHARS,
    PROFILE_SOURCE_ID,
    PROFILE_SOURCE_KIND,
    PROFILE_SOURCE_LABEL,
    ContextSource,
    FactView,
    SnapshotView,
    Solution,
    SourceRef,
    fact_display_id,
    snapshot_hash,
)
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.ports import BlobStore, DocumentExtractor, UnitOfWork, UnitOfWorkFactory
from gtm_studio.services.solutions import SOLUTION_ENTITY

DEFAULT_NOTE_LABEL = "Note"
PROFILE_SOURCE = SourceRef(id=PROFILE_SOURCE_ID, kind=PROFILE_SOURCE_KIND, label=PROFILE_SOURCE_LABEL, seq=0)
_PROFILE_NOT_REMOVABLE = "the competitor profile comes from the catalog: edit competitors.yaml to change it"


class ContextService:
    """``blobs`` and ``extractor`` are needed only by ``add_document``; the services that read facts (a job
    building a snapshot) don't pass them. ``catalog`` is how the shared competitor profile reaches a solution;
    without it (or with no catalog loaded) a solution has only the context its people supplied."""

    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        clock: Callable[[], datetime] = utcnow,
        *,
        blobs: BlobStore | None = None,
        extractor: DocumentExtractor | None = None,
        limits: DocumentLimits | None = None,
        catalog: CatalogService | None = None,
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._catalog = catalog
        self._blobs = blobs
        self._extractor = extractor
        self._limits = limits or DocumentLimits()

    def add_note(self, actor: Actor, solution_id: str, text: str, title: str | None = None) -> FactView:
        """One note is one source and one fact, keypath ``note.<seq>``. ``InvalidInputError`` for an empty
        or over-long text or title; ``NotFoundError`` for an unknown solution."""
        body = text.strip()
        if not body:
            raise InvalidInputError("the note is empty")
        if len(body) > NOTE_MAX_CHARS:
            raise InvalidInputError(f"the note is longer than {NOTE_MAX_CHARS} characters")
        heading = (title or "").strip()
        if len(heading) > LABEL_MAX_CHARS:
            raise InvalidInputError(f"the title is longer than {LABEL_MAX_CHARS} characters")
        label = heading or DEFAULT_NOTE_LABEL
        with self._uow_factory() as uow:
            _require_solution(uow, solution_id)
            source = uow.context.add_source(solution_id, "note", label, actor.id, at=self._clock())
            keypath = f"note.{source.seq}"
            version, _ = uow.context.add_fact_version(
                solution_id, keypath, source_id=source.id, label=label, value=body
            )
            uow.audit.record(
                actor,
                AuditAction.CONTEXT_NOTE_ADDED,
                SOLUTION_ENTITY,
                solution_id,
                details={
                    "source_id": source.id,
                    "seq": source.seq,
                    "fact_id": fact_display_id(keypath),
                    "value_hash": version.value_hash,
                    "characters": len(body),
                },
            )
        return FactView(
            keypath=keypath,
            label=version.label,
            value=version.value,
            value_hash=version.value_hash,
            version=version.version,
            version_id=version.id,
            context_key=version.context_key,
            confirmed=version.confirmed,
            source=SourceRef(id=source.id, kind=source.kind, label=source.label, seq=source.seq),
        )

    def add_document(self, actor: Actor, solution_id: str, filename: str, data: bytes) -> DocumentAdded:
        """Store an uploaded file, read it and add it as one ``document`` source with a fact per heading
        chunk, keypath ``doc.<seq>.<slug>``. The same bytes added again to the solution return the existing
        source and write nothing (a removed source doesn't count: adding the file again restores its facts
        under a new ``seq``).

        ``NotFoundError`` for an unknown solution (checked first, before any work), ``PayloadTooLargeError``
        over ``limits.max_upload_bytes``, ``InvalidInputError`` for an empty file or one the extractor
        refuses. Nothing is stored when the file is refused. The text is read **outside** any transaction. A
        crash between storing the bytes and committing leaves an unreferenced file, which is harmless: it is
        named by its content, so the next upload of the same bytes reuses it.
        """
        if self._blobs is None or self._extractor is None:
            raise RuntimeError("this ContextService was built without a BlobStore and a DocumentExtractor")
        if not data:
            raise InvalidInputError("the file is empty")
        if len(data) > self._limits.max_upload_bytes:
            raise PayloadTooLargeError(f"the file is larger than {_size_text(self._limits.max_upload_bytes)}")
        name = display_file_name(filename)
        with self._uow_factory() as uow:
            _require_solution(uow, solution_id)
        extracted = self._extractor.extract(name, data)
        blob = self._blobs.put(data, suffix=file_suffix(name))
        with self._uow_factory() as uow:
            _require_solution(uow, solution_id)  # again: the solution may have been deleted meanwhile
            existing = uow.context.find_live_source_by_blob(solution_id, blob.key)
            if existing is not None:
                return DocumentAdded(_source_ref(existing), _recorded_chunks(existing), created=False)
            source = uow.context.add_source(
                solution_id,
                "document",
                name,
                actor.id,
                at=self._clock(),
                blob_key=blob.key,
                meta={
                    "sha256": blob.sha256,
                    "size": blob.size,
                    "chunks": len(extracted.chunks),
                    "title": extracted.title,
                },
            )
            for chunk in extracted.chunks:
                uow.context.add_fact_version(
                    solution_id,
                    f"doc.{source.seq}.{chunk.slug}",
                    source_id=source.id,
                    label=chunk.heading,
                    value=chunk.text,
                )
            uow.audit.record(
                actor,
                AuditAction.CONTEXT_DOCUMENT_ADDED,
                SOLUTION_ENTITY,
                solution_id,
                details={
                    "source_id": source.id,
                    "seq": source.seq,
                    "sha256": blob.sha256,
                    "size": blob.size,
                    "chunks": len(extracted.chunks),
                },
            )
            return DocumentAdded(_source_ref(source), len(extracted.chunks), created=True)

    def remove_source(self, actor: Actor, solution_id: str, source_id: str) -> None:
        """Hide a source and its facts from the current facts and from every later snapshot. Nothing is
        deleted, and earlier snapshots still hold what it supplied. Removing a source that is already
        removed does nothing (and audits nothing). ``NotFoundError`` when the solution has no such source."""
        with self._uow_factory() as uow:
            _require_solution(uow, solution_id)
            if source_id == PROFILE_SOURCE_ID:
                raise InvalidInputError(_PROFILE_NOT_REMOVABLE)
            source = uow.context.get_source(solution_id, source_id)
            if source is None:
                raise NotFoundError("no such source")
            if source.kind == PROFILE_SOURCE_KIND:
                raise InvalidInputError(_PROFILE_NOT_REMOVABLE)
            if source.is_removed:
                return
            uow.context.mark_source_removed(source_id, actor.id, at=self._clock())
            uow.audit.record(
                actor,
                AuditAction.CONTEXT_SOURCE_REMOVED,
                SOLUTION_ENTITY,
                solution_id,
                details={"source_id": source.id, "seq": source.seq, "kind": source.kind},
            )

    def current_facts(self, solution_id: str) -> list[FactView]:
        """Every fact at its current version, by source then keypath: what the people added, then the shared
        competitor profile's facts when the solution's plan needs them. A read never writes, so those are
        shown as the profile has them now, under the source ``PROFILE_SOURCE``. (A snapshot orders by source
        ``seq``, so a note added after the profile was first stored follows it there. The hash does not care.)
        ``NotFoundError`` for an unknown solution."""
        with self._uow_factory() as uow:
            solution = _require_solution(uow, solution_id)
            wanted, _ = self._profile_facts(uow, solution)
            return _overlay(uow.context.current_facts(solution_id), wanted)

    def current_facts_many(self, solution_ids: Collection[str]) -> dict[str, list[FactView]]:
        """``current_facts`` for many solutions at once, with the same profile overlay, in a fixed number of
        queries whatever the number of solutions. An unknown solution is left out; so is everything when no
        catalog is loaded and the profile has no say (the stored facts are still returned)."""
        with self._uow_factory() as uow:
            solutions = uow.solutions.get_many(list(solution_ids))
            ids = list(solutions)
            stored = uow.context.current_facts_many(ids)
            opted = uow.solutions.opted_in_assets_many(ids)
        catalog = self._loaded_catalog()
        tiers = {tier.key for tier in catalog.tiers.tiers} if catalog is not None else set[str]()
        found: dict[str, list[FactView]] = {}
        for solution_id, solution in solutions.items():
            facts = stored.get(solution_id, [])
            wanted: list[ProfileFact] = []
            if catalog is not None and (solution.tier_key is None or solution.tier_key in tiers):
                own = [fact for fact in facts if fact.source.kind != PROFILE_SOURCE_KIND]
                choices = PlanChoices(true_context_keys(own), frozenset(opted.get(solution_id, frozenset())))
                if profile_applies(catalog, solution.tier_key, choices):
                    wanted = catalog.competitors.facts()
            found[solution_id] = _overlay(facts, wanted)
        return found

    def _loaded_catalog(self) -> Catalog | None:
        if self._catalog is None:
            return None
        try:
            return self._catalog.current
        except NotFoundError:
            return None

    def plan_choices(self, solution_id: str) -> PlanChoices:
        """What the solution adds to its tier's plan (S32b): the context keys a confirmed fact says yes to,
        and the optional assets a person opted into. A read: it never writes and never starts anything.
        ``NotFoundError`` for an unknown solution."""
        with self._uow_factory() as uow:
            return _plan_choices(uow, _require_solution(uow, solution_id))

    def has_context(self, solution_id: str) -> bool:
        """True when a person has supplied at least one live fact. The shared profile alone doesn't count."""
        with self._uow_factory() as uow:
            _require_solution(uow, solution_id)
            return any(f.source.kind != PROFILE_SOURCE_KIND for f in uow.context.current_facts(solution_id))

    def build_snapshot(self, actor: Actor | None, solution_id: str) -> SnapshotView:
        """Freeze the current facts, with the shared competitor profile's when the plan needs it (stored
        first, see ``_sync_profile``). Idempotent by content: when a snapshot with the same hash exists it is
        returned and nothing is written. ``actor`` is None for a background job."""
        with self._uow_factory() as uow:
            solution = _require_solution(uow, solution_id)
            wanted, catalog_hash = self._profile_facts(uow, solution)
            if wanted:
                self._sync_profile(uow, actor, solution_id, wanted, catalog_hash)
            stored = uow.context.current_facts(solution_id)
            # After the sync the stored profile facts are exactly ``wanted``. With none wanted, any that an
            # earlier tier left behind are not part of this solution's context.
            facts = stored if wanted else [f for f in stored if f.source.kind != PROFILE_SOURCE_KIND]
            digest = snapshot_hash(facts)
            existing = uow.context.find_snapshot(solution_id, digest)
            if existing is not None:
                return SnapshotView(existing, tuple(uow.context.snapshot_facts(existing.id)))
            snapshot = uow.context.create_snapshot(solution_id, digest, facts)
            uow.audit.record(
                actor,
                AuditAction.CONTEXT_SNAPSHOT_BUILT,
                SOLUTION_ENTITY,
                solution_id,
                details={
                    "snapshot_id": snapshot.id,
                    "content_hash": snapshot.content_hash,
                    "fact_count": len(facts),
                },
            )
            return SnapshotView(snapshot, tuple(facts))

    def current_snapshot_hash(self, solution_id: str) -> str:
        """The hash a snapshot built now would have. Writes nothing."""
        return snapshot_hash(self.current_facts(solution_id))

    def _profile_facts(self, uow: UnitOfWork, solution: Solution) -> tuple[list[ProfileFact], str | None]:
        """``(the profile's facts this solution needs, the catalog's version hash)``: none when the plan
        doesn't need the profile, or when there is no catalog. The plan includes the assets that applied
        triggers and opt-ins add, so a triggered battlecard brings the profile with it."""
        if self._catalog is None:
            return [], None
        try:
            catalog = self._catalog.current
        except NotFoundError:
            return [], None
        if not profile_applies(catalog, solution.tier_key, _plan_choices(uow, solution)):
            return [], None
        return catalog.competitors.facts(), catalog.version_hash

    def _sync_profile(
        self,
        uow: UnitOfWork,
        actor: Actor | None,
        solution_id: str,
        wanted: list[ProfileFact],
        catalog_hash: str | None,
    ) -> None:
        """Make the solution's stored profile facts equal ``wanted``. Nothing changes, and nothing is audited,
        when they already are. Otherwise the old ``profile`` source is removed and a new one holds every fact:
        a competitor or field the profile dropped leaves with the old source, which a fact can't do by
        itself. The facts keep their keypaths, so earlier citations still point at them."""
        stored = {
            fact.keypath: fact.value_hash
            for fact in uow.context.current_facts(solution_id)
            if fact.source.kind == PROFILE_SOURCE_KIND
        }
        old = uow.context.find_live_source_by_kind(solution_id, PROFILE_SOURCE_KIND)
        if old is not None and stored == {fact.keypath: fact.value_hash for fact in wanted}:
            return
        now = self._clock()
        by = actor.id if actor else None
        if old is not None:
            uow.context.mark_source_removed(old.id, by, at=now)
        source = uow.context.add_source(
            solution_id, PROFILE_SOURCE_KIND, PROFILE_SOURCE_LABEL, by, at=now, meta={"facts": len(wanted)}
        )
        for fact in wanted:
            uow.context.add_fact_version(
                solution_id,
                fact.keypath,
                source_id=source.id,
                label=fact.label,
                value=fact.value,
                context_key=fact.context_key,
            )
        uow.audit.record(
            actor,
            AuditAction.CONTEXT_PROFILE_SYNCED,
            SOLUTION_ENTITY,
            solution_id,
            details={
                "source_id": source.id,
                "seq": source.seq,
                "replaced_source_id": old.id if old else None,
                "fact_count": len(wanted),
                "catalog_version_hash": catalog_hash,
            },
        )


def _plan_choices(uow: UnitOfWork, solution: Solution) -> PlanChoices:
    """The trigger facts and opt-ins behind the solution's plan. The profile's own facts are left out: they
    answer no trigger, and counting them would make the profile decide whether the profile applies."""
    own = [fact for fact in uow.context.current_facts(solution.id) if fact.source.kind != PROFILE_SOURCE_KIND]
    return PlanChoices(true_context_keys(own), frozenset(uow.solutions.opted_in_assets(solution.id)))


def _overlay(stored: list[FactView], wanted: list[ProfileFact]) -> list[FactView]:
    """What the people added, then the profile's facts as it has them now, by keypath (the order a stored
    source's facts come back in, so the list does not reorder once a snapshot stores them). Profile facts
    already stored in the solution are left out: ``wanted`` replaces them (it may have dropped some, or none
    may be needed)."""
    own = [fact for fact in stored if fact.source.kind != PROFILE_SOURCE_KIND]
    return own + [
        FactView(
            keypath=fact.keypath,
            label=fact.label,
            value=fact.value,
            value_hash=fact.value_hash,
            version=0,  # not stored: a snapshot stores it
            version_id="",
            context_key=fact.context_key,
            confirmed=True,
            source=PROFILE_SOURCE,
        )
        for fact in sorted(wanted, key=lambda fact: fact.keypath)
    ]


def _require_solution(uow: UnitOfWork, solution_id: str) -> Solution:
    """The solution, or ``NotFoundError`` when it doesn't exist."""
    solution = uow.solutions.get(solution_id)
    if solution is None:
        raise NotFoundError("no such solution")
    return solution


def _size_text(size: int) -> str:
    """``10485760`` as ``10 MB``, for a message a person reads."""
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.3g} MB"
    if size >= 1024:
        return f"{size / 1024:.3g} KB"
    return f"{size} bytes"


def _source_ref(source: ContextSource) -> SourceRef:
    return SourceRef(id=source.id, kind=source.kind, label=source.label, seq=source.seq)


def _recorded_chunks(source: ContextSource) -> int:
    """The chunk count ``add_document`` stored in the source's ``meta``."""
    chunks = (source.meta or {}).get("chunks")
    return chunks if isinstance(chunks, int) else 0
