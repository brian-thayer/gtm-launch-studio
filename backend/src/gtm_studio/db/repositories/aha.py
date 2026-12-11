"""SQLAlchemy implementations of the ``AhaUploadRepository`` and ``AhaImportRepository`` ports
(``services/ports.py``)."""

from collections.abc import Collection, Sequence
from datetime import datetime, timedelta
from typing import cast

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, aliased

from gtm_studio.db.models.aha import AhaImport as ImportRow
from gtm_studio.db.models.aha import AhaImportSolution as ImportSolutionRowModel
from gtm_studio.db.models.aha import AhaUpload as AhaUploadRow
from gtm_studio.db.models.identity import User as UserRow
from gtm_studio.db.models.solution import ContextSource as SourceRow
from gtm_studio.db.models.solution import Fact as FactRow
from gtm_studio.db.models.solution import FactVersion as FactVersionRow
from gtm_studio.domain.aha import AhaUpload
from gtm_studio.domain.changes import (
    FactStep,
    ImportEntry,
    ImportRecord,
    ImportSolutionRow,
    LastImport,
    StoredOutcome,
)

_IN_CHUNK = 400  # values per IN (...): well under SQLite's variable limit


class SqlAhaUploadRepository:
    """Reads and writes through the ``Session`` it is given. It flushes but never commits: the unit of
    work does."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def record(
        self, user_id: str, blob_key: str, filename: str, size: int, *, at: datetime
    ) -> tuple[AhaUpload, bool]:
        row = self._find(user_id, blob_key)
        if row is not None:
            return _upload(row), False
        row = AhaUploadRow(
            blob_key=blob_key, filename=filename, size=size, uploaded_by_user_id=user_id, created_at=at
        )
        self._session.add(row)
        self._session.flush()
        return _upload(row), True

    def get(self, user_id: str, blob_key: str) -> AhaUpload | None:
        row = self._find(user_id, blob_key)
        return _upload(row) if row is not None else None

    def _find(self, user_id: str, blob_key: str) -> AhaUploadRow | None:
        return self._session.scalar(
            select(AhaUploadRow).where(
                AhaUploadRow.uploaded_by_user_id == user_id, AhaUploadRow.blob_key == blob_key
            )
        )


def _upload(row: AhaUploadRow) -> AhaUpload:
    return AhaUpload(
        id=row.id,
        blob_key=row.blob_key,
        filename=row.filename,
        size=row.size,
        uploaded_by_user_id=row.uploaded_by_user_id,
    )


class SqlAhaImportRepository:
    """Import records over one ``Session``. Flushes, never commits."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def create(self, upload_id: str, sheet: str, user_id: str, *, at: datetime) -> ImportRecord:
        # Strictly later than the newest import, as the audit log does: the Windows clock ticks every 1 to 15
        # ms, and two imports in one tick would otherwise be "newest first" by random ID.
        newest = self._session.scalar(select(func.max(ImportRow.at)))
        if newest is not None and at <= newest:
            at = newest + timedelta(microseconds=1)
        row = ImportRow(
            upload_id=upload_id, sheet=sheet[:200], imported_by_user_id=user_id, at=at, summary={}
        )
        self._session.add(row)
        self._session.flush()
        return _record(row)

    def set_summary(self, import_id: str, summary: dict[str, int]) -> None:
        row = self._session.get_one(ImportRow, import_id)
        row.summary = dict(summary)
        self._session.flush()

    def add_solutions(self, import_id: str, rows: Sequence[ImportSolutionRow]) -> None:
        for row in rows:
            self._session.add(
                ImportSolutionRowModel(
                    import_id=import_id,
                    solution_id=row.solution_id,
                    outcome=row.outcome,
                    launch_id=row.launch_id,
                    from_launch_id=row.from_launch_id,
                    moved=row.moved,
                    facts_added=row.facts_added,
                    facts_changed=row.facts_changed,
                    facts_retired=row.facts_retired,
                )
            )
        self._session.flush()

    def get(self, import_id: str) -> ImportRecord | None:
        row = self._session.get(ImportRow, import_id)
        return _record(row) if row is not None else None

    def for_launch(self, launch_id: str) -> list[ImportEntry]:
        found = self._session.execute(
            select(ImportSolutionRowModel, ImportRow, AhaUploadRow.filename, UserRow.display_name)
            .join(ImportRow, ImportRow.id == ImportSolutionRowModel.import_id)
            .join(AhaUploadRow, AhaUploadRow.id == ImportRow.upload_id)
            .join(UserRow, UserRow.id == ImportRow.imported_by_user_id)
            .where(
                or_(
                    ImportSolutionRowModel.launch_id == launch_id,
                    ImportSolutionRowModel.from_launch_id == launch_id,
                )
            )
            .order_by(ImportRow.at.desc(), ImportRow.id.desc(), ImportSolutionRowModel.solution_id)
        )
        grouped: dict[str, tuple[ImportRow, str, str, list[ImportSolutionRow]]] = {}
        for solution_row, record, filename, importer in found:
            if record.id not in grouped:
                grouped[record.id] = (record, filename, importer, [])
            grouped[record.id][3].append(_solution_row(solution_row))
        return [
            ImportEntry(_record(record), filename, importer, tuple(rows))
            for record, filename, importer, rows in grouped.values()
        ]

    def solution_rows(self, import_id: str, launch_id: str | None = None) -> list[ImportSolutionRow]:
        query = select(ImportSolutionRowModel).where(ImportSolutionRowModel.import_id == import_id)
        if launch_id is not None:
            query = query.where(
                or_(
                    ImportSolutionRowModel.launch_id == launch_id,
                    ImportSolutionRowModel.from_launch_id == launch_id,
                )
            )
        return [
            _solution_row(row)
            for row in self._session.scalars(query.order_by(ImportSolutionRowModel.solution_id))
        ]

    def fact_steps(self, import_id: str, solution_ids: Collection[str]) -> list[FactStep]:
        previous = aliased(FactVersionRow)
        wanted = sorted(set(solution_ids))
        steps: list[FactStep] = []
        for start in range(0, len(wanted), _IN_CHUNK):
            chunk = wanted[start : start + _IN_CHUNK]
            found = self._session.execute(
                select(
                    FactRow.solution_id,
                    FactRow.keypath,
                    FactVersionRow.label,
                    FactVersionRow.value,
                    FactVersionRow.retired,
                    previous.value,
                    previous.retired,
                )
                .select_from(FactVersionRow)
                .join(SourceRow, SourceRow.id == FactVersionRow.source_id)
                .join(FactRow, FactRow.id == FactVersionRow.fact_id)
                .outerjoin(
                    previous,
                    and_(
                        previous.fact_id == FactVersionRow.fact_id,
                        previous.version == FactVersionRow.replaces_version,
                    ),
                )
                .where(SourceRow.import_id == import_id, FactRow.solution_id.in_(chunk))
            )
            steps.extend(
                FactStep(
                    solution_id=solution_id,
                    keypath=keypath,
                    label=label,
                    value=value,
                    retired=retired,
                    previous_value=previous_value,
                    previous_retired=bool(previous_retired),
                )
                for solution_id, keypath, label, value, retired, previous_value, previous_retired in found
            )
        return steps

    def last_for(self, solution_ids: Collection[str]) -> dict[str, LastImport]:
        wanted = sorted(set(solution_ids))
        last: dict[str, LastImport] = {}
        for start in range(0, len(wanted), _IN_CHUNK):
            chunk = wanted[start : start + _IN_CHUNK]
            ranked = (
                select(
                    ImportSolutionRowModel.solution_id.label("solution_id"),
                    ImportSolutionRowModel.import_id.label("import_id"),
                    ImportRow.at.label("at"),
                    (
                        ImportSolutionRowModel.facts_added
                        + ImportSolutionRowModel.facts_changed
                        + ImportSolutionRowModel.facts_retired
                    ).label("written"),
                    func.row_number()
                    .over(
                        partition_by=ImportSolutionRowModel.solution_id,
                        order_by=(ImportRow.at.desc(), ImportRow.id.desc()),
                    )
                    .label("rank"),
                )
                .join(ImportRow, ImportRow.id == ImportSolutionRowModel.import_id)
                .where(ImportSolutionRowModel.solution_id.in_(chunk))
                .subquery()
            )
            for solution_id, import_id, at, written in self._session.execute(
                select(ranked.c.solution_id, ranked.c.import_id, ranked.c.at, ranked.c.written).where(
                    ranked.c.rank == 1
                )
            ):
                last[solution_id] = LastImport(import_id, at, written > 0)
        return last


def _record(row: ImportRow) -> ImportRecord:
    return ImportRecord(
        id=row.id,
        upload_id=row.upload_id,
        sheet=row.sheet,
        imported_by_user_id=row.imported_by_user_id,
        at=row.at,
        summary={key: int(value) for key, value in (row.summary or {}).items()},
    )


def _solution_row(row: ImportSolutionRowModel) -> ImportSolutionRow:
    return ImportSolutionRow(
        solution_id=row.solution_id,
        outcome=cast(StoredOutcome, row.outcome),
        launch_id=row.launch_id,
        from_launch_id=row.from_launch_id,
        moved=row.moved,
        facts_added=row.facts_added,
        facts_changed=row.facts_changed,
        facts_retired=row.facts_retired,
    )
