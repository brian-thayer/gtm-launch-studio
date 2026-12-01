"""A solution's context: notes and documents in, sources out, the current facts, and frozen snapshots
(ADR-0003, ADR-0007).

Every state change is audited in the unit of work that makes it. The audit ``details`` hold IDs, sequence
numbers and hashes, never a note's or document's text, title or file name.
"""

from collections.abc import Callable
from datetime import datetime

from gtm_studio.domain.audit import AuditAction
from gtm_studio.domain.clock import utcnow
from gtm_studio.domain.documents import DocumentAdded, DocumentLimits, display_file_name, file_suffix
from gtm_studio.domain.errors import InvalidInputError, NotFoundError, PayloadTooLargeError
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.solution import (
    LABEL_MAX_CHARS,
    NOTE_MAX_CHARS,
    ContextSource,
    FactView,
    SnapshotView,
    SourceRef,
    fact_display_id,
    snapshot_hash,
)
from gtm_studio.services.ports import BlobStore, DocumentExtractor, UnitOfWork, UnitOfWorkFactory
from gtm_studio.services.solutions import SOLUTION_ENTITY

DEFAULT_NOTE_LABEL = "Note"


class ContextService:
    """``blobs`` and ``extractor`` are needed only by ``add_document``; the services that read facts (a job
    building a snapshot) don't pass them."""

    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        clock: Callable[[], datetime] = utcnow,
        *,
        blobs: BlobStore | None = None,
        extractor: DocumentExtractor | None = None,
        limits: DocumentLimits | None = None,
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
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
            source = uow.context.get_source(solution_id, source_id)
            if source is None:
                raise NotFoundError("no such source")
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
        """Every fact at its current version, by source then keypath. ``NotFoundError`` for an unknown
        solution."""
        with self._uow_factory() as uow:
            _require_solution(uow, solution_id)
            return uow.context.current_facts(solution_id)

    def build_snapshot(self, actor: Actor | None, solution_id: str) -> SnapshotView:
        """Freeze the current facts. Idempotent by content: when a snapshot with the same hash exists it is
        returned and nothing is written. ``actor`` is None for a background job."""
        with self._uow_factory() as uow:
            _require_solution(uow, solution_id)
            facts = uow.context.current_facts(solution_id)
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
        with self._uow_factory() as uow:
            _require_solution(uow, solution_id)
            return snapshot_hash(uow.context.current_facts(solution_id))


def _require_solution(uow: UnitOfWork, solution_id: str) -> None:
    if uow.solutions.get(solution_id) is None:
        raise NotFoundError("no such solution")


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
