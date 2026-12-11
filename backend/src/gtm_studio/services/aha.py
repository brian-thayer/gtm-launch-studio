"""Aha! export import: preview an uploaded file, then turn one row into facts (ADR-0007).

The preview stores the upload (audited) and shows how every column would be read; nothing is written to a
solution until a person imports a row. Importing never sets the tier and never starts anything (invariant
2): the file's tier column is only a hint. Every state change is audited in the unit of work that makes it,
and the audit ``details`` hold IDs, counts and the sheet name, never a cell's text.
"""

from collections.abc import Callable, Collection, Sequence
from datetime import datetime
from typing import Any

import structlog

from gtm_studio.domain.aha import (
    PICKER_ROWS,
    SAMPLE_CHARS,
    AhaColumnsConfig,
    AhaImported,
    AhaLimits,
    AhaPreview,
    AhaUpload,
    ColumnInfo,
    ColumnPreview,
    RowRef,
    SelectedRow,
    SheetSummary,
    SheetTable,
    cell_text,
    classify_columns,
    plan_row,
    row_label,
    tier_hint,
)
from gtm_studio.domain.audit import AuditAction
from gtm_studio.domain.catalog import Tier
from gtm_studio.domain.clock import utcnow
from gtm_studio.domain.documents import display_file_name, file_suffix
from gtm_studio.domain.errors import InvalidInputError, NotFoundError
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.solution import LABEL_MAX_CHARS, NAME_MAX_CHARS, SourceRef, fact_display_id, value_hash
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.launches import LaunchAccess
from gtm_studio.services.ports import AhaTableReader, BlobStore, UnitOfWorkFactory
from gtm_studio.services.solutions import SOLUTION_ENTITY

log = structlog.get_logger()

AHA_UPLOAD_ENTITY = "aha_upload"  # audit_events.entity_type, and the entity_id is the aha_uploads row's ID


class AhaImportService:
    """``columns`` is the parsed ``config/aha_columns.yaml``; the service drops the concepts whose context
    key the loaded catalog doesn't have, each time (the catalog can be reloaded)."""

    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        catalog: CatalogService,
        columns: AhaColumnsConfig,
        *,
        blobs: BlobStore,
        reader: AhaTableReader,
        limits: AhaLimits | None = None,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._uow_factory = uow_factory
        self._catalog = catalog
        self._columns = columns
        self._blobs = blobs
        self._reader = reader
        self._limits = limits or AhaLimits()
        self._clock = clock

    # ------------------------------------------------------------------ preview
    def preview(
        self, actor: Actor, filename: str, data: bytes, *, sheet: str | None = None, row: int | None = None
    ) -> AhaPreview:
        """Store the upload for ``actor`` and describe it: its sheets with their row labels, and how each
        column of one row would be read (the first sheet with data and its first row unless ``sheet`` and
        ``row`` say otherwise). The first time ``actor`` uploads these bytes it is audited as
        ``import.aha_uploaded`` (blob key and size, in the same unit of work as the ``aha_uploads`` row);
        the same bytes again are the same blob and write nothing.

        ``NotFoundError`` when no catalog is loaded; ``PayloadTooLargeError`` or ``InvalidInputError`` when
        the reader refuses the file (nothing is stored then) or ``sheet`` / ``row`` name nothing.
        """
        config, tiers = self._reading_setup()
        name = display_file_name(filename)
        tables = self._reader.read(name, data)
        selection = _select(tables, sheet, row)  # a bad choice is refused before anything is stored
        blob = self._blobs.put(data, suffix=file_suffix(name))
        with self._uow_factory() as uow:
            upload, is_new = uow.aha_uploads.record(actor.id, blob.key, name, blob.size, at=self._clock())
            if is_new:  # previewing the same file again (another row) changes nothing, so it is not audited
                uow.audit.record(
                    actor,
                    AuditAction.IMPORT_AHA_UPLOADED,
                    AHA_UPLOAD_ENTITY,
                    upload.id,
                    details={"blob_key": blob.key, "size": blob.size},
                )
        log.info("aha_file_uploaded", blob_key=blob.key, size=blob.size, sheets=len(tables))
        return AhaPreview(
            blob_key=blob.key,
            sheets=tuple(_summary(table, config) for table in tables),
            selected=_selected_row(selection, config, tiers) if selection is not None else None,
        )

    # ------------------------------------------------------------------ import
    def import_row(
        self,
        actor: Actor,
        blob_key: str,
        sheet: str,
        row_index: int,
        *,
        solution_id: str | None = None,
        include_ignored: Collection[str] = (),
        exclude_columns: Collection[str] = (),
    ) -> AhaImported:
        """Turn one row of an export ``actor`` uploaded into facts, in a new solution (``solution_id`` None,
        named after the row) or an existing one. One ``aha_file`` source holds the new and changed values;
        a value that is already the fact's current one adds nothing, and a column this file lacks keeps its
        earlier facts. When nothing is new or changed (and no solution is created) nothing is written, not
        even a source or an audit event.

        ``NotFoundError`` for an upload that isn't ``actor``'s, a solution or a catalog that doesn't exist;
        ``InvalidInputError`` for a sheet, row or column that isn't in the file, a row with no values, or a
        row that would make more facts than the limit.
        """
        config, tiers = self._reading_setup()
        upload = self._upload(actor, blob_key)
        tables = self._reader.read(upload.filename, self._blobs.get(blob_key))
        table = next((t for t in tables if t.name == sheet), None)
        if table is None:
            raise InvalidInputError("no such sheet")
        columns = classify_columns(table, config)
        known = {info.header for info in columns}
        for header in (*include_ignored, *exclude_columns):
            if header not in known:
                raise InvalidInputError("a column named in the request is not in the file")
        drafts = plan_row(table, row_index, config, include_ignored, exclude_columns)
        if not drafts:
            raise InvalidInputError("the row has no values to import")
        if len(drafts) > self._limits.max_row_facts:
            raise InvalidInputError(f"the row would make more than {self._limits.max_row_facts} facts")
        label = row_label(table, row_index, config)
        shown = label or f"Row {row_index + 1}"
        hint = _tier_hint(table, row_index, columns, config, tiers)

        with self._uow_factory() as uow:
            created = None
            if solution_id is None:
                created = uow.solutions.create(
                    (label or f"{upload.filename} row {row_index + 1}")[:NAME_MAX_CHARS],
                    None,
                    actor.id,
                    at=self._clock(),
                )
                uow.audit.record(
                    actor,
                    AuditAction.SOLUTION_CREATED,
                    SOLUTION_ENTITY,
                    created.id,
                    details={"name": created.name},
                )
                target = created.id
            else:
                existing = uow.solutions.get(solution_id)
                if existing is None:
                    raise NotFoundError("no such solution")
                LaunchAccess.require(uow, actor, existing)
                target = solution_id
            current = {fact.keypath: fact.value_hash for fact in uow.context.current_facts(target)}
            if created is None and all(current.get(d.keypath) == value_hash(d.value) for d in drafts):
                return AhaImported(
                    solution_id=target,
                    created_solution=False,
                    source=None,
                    added=(),
                    changed=(),
                    unchanged=tuple(fact_display_id(d.keypath) for d in drafts),
                    tier_hint=hint,
                )
            source = uow.context.add_source(
                target,
                "aha_file",
                f"{shown} ({upload.filename})"[:LABEL_MAX_CHARS],
                actor.id,
                at=self._clock(),
                blob_key=blob_key,
                meta=_source_meta(sheet, row_index, label, columns, include_ignored, exclude_columns),
            )
            added: list[str] = []
            changed: list[str] = []
            unchanged: list[str] = []
            for draft in drafts:
                _, written = uow.context.add_fact_version(
                    target,
                    draft.keypath,
                    source_id=source.id,
                    label=draft.label,
                    value=draft.value,
                    context_key=draft.context_key,
                )
                bucket = unchanged if not written else changed if draft.keypath in current else added
                bucket.append(fact_display_id(draft.keypath))
            uow.audit.record(
                actor,
                AuditAction.IMPORT_AHA_ROW_IMPORTED,
                SOLUTION_ENTITY,
                target,
                details={
                    "source_id": source.id,
                    "seq": source.seq,
                    "sheet": sheet,
                    "row_index": row_index,
                    "added": len(added),
                    "changed": len(changed),
                    "unchanged": len(unchanged),
                    "created_solution": created is not None,
                },
            )
            return AhaImported(
                solution_id=target,
                created_solution=created is not None,
                source=SourceRef(id=source.id, kind=source.kind, label=source.label, seq=source.seq),
                added=tuple(added),
                changed=tuple(changed),
                unchanged=tuple(unchanged),
                tier_hint=hint,
            )

    # ------------------------------------------------------------------ helpers
    def _reading_setup(self) -> tuple[AhaColumnsConfig, Sequence[Tier]]:
        """The aliases the loaded catalog can use, and its tiers. ``NotFoundError`` with no catalog."""
        catalog = self._catalog.current
        config, skipped = self._columns.restricted_to(catalog.context_keys)
        if skipped:
            log.warning("aha_columns_skipped", reason="context key not in the catalog", keys=list(skipped))
        return config, catalog.tiers_by_rank()

    def _upload(self, actor: Actor, blob_key: str) -> AhaUpload:
        with self._uow_factory() as uow:
            upload = uow.aha_uploads.get(actor.id, blob_key)
        if upload is None:  # someone else's upload looks exactly like none at all
            raise NotFoundError("no such upload")
        return upload


def _select(
    tables: Sequence[SheetTable], sheet: str | None, row: int | None
) -> tuple[SheetTable, int] | None:
    """The table and row a preview details. The first table with data and its first row unless asked."""
    if sheet is None:
        table = next((t for t in tables if t.rows), tables[0])
    else:
        found = next((t for t in tables if t.name == sheet), None)
        if found is None:
            raise InvalidInputError("no such sheet")
        table = found
    if not table.rows:
        if row is not None:
            raise InvalidInputError("no such row")
        return None
    index = 0 if row is None else row
    if not 0 <= index < len(table.rows):
        raise InvalidInputError("no such row")
    return table, index


def _summary(table: SheetTable, config: AhaColumnsConfig) -> SheetSummary:
    count = min(len(table.rows), PICKER_ROWS)
    return SheetSummary(
        name=table.name,
        row_count=len(table.rows),
        columns=table.headers,
        rows=tuple(RowRef(i, row_label(table, i, config) or f"Row {i + 1}") for i in range(count)),
    )


def _sample(text: str) -> str:
    one_line = " ".join(text.split())
    return one_line if len(one_line) <= SAMPLE_CHARS else one_line[:SAMPLE_CHARS].rstrip() + "..."


def _selected_row(
    selection: tuple[SheetTable, int], config: AhaColumnsConfig, tiers: Sequence[Tier]
) -> SelectedRow:
    table, index = selection
    columns = classify_columns(table, config)
    cells = table.rows[index]
    return SelectedRow(
        sheet=table.name,
        row=index,
        label=row_label(table, index, config) or f"Row {index + 1}",
        columns=tuple(
            ColumnPreview(
                header=info.header,
                slug=info.slug,
                role=info.role,
                context_key=info.context_key,
                has_value=bool(cell),
                sample=_sample(cell_text(cell)),
            )
            for info, cell in zip(columns, cells, strict=True)
        ),
        tier_hint=_tier_hint(table, index, columns, config, tiers),
    )


def _tier_hint(
    table: SheetTable,
    row_index: int,
    columns: Sequence[ColumnInfo],
    config: AhaColumnsConfig,
    tiers: Sequence[Tier],
) -> str | None:
    """The tier the row's tier column names, if the config has one and the value is a tier."""
    if config.tier_context_key is None:
        return None
    for info, cell in zip(columns, table.rows[row_index], strict=True):
        if info.context_key == config.tier_context_key and cell:
            return tier_hint(cell_text(cell), tiers)
    return None


def _source_meta(
    sheet: str,
    row_index: int,
    label: str | None,
    columns: Sequence[ColumnInfo],
    include_ignored: Collection[str],
    exclude: Collection[str],
) -> dict[str, Any]:
    """How the file was read: the sheet, the row's position and label and each column's role. Never a
    cell's text (the label is the one value taken from a cell, because it names the row)."""
    return {
        "sheet": sheet,
        "row_index": row_index,
        "row_label": label,
        "columns": [
            {
                "header": info.header,
                "slug": info.slug,
                "role": info.role,
                "context_key": info.context_key,
                "imported": info.header not in exclude
                and (info.role != "ignored" or info.header in include_ignored),
            }
            for info in columns
        ],
    }
