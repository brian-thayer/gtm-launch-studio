"""SQLAlchemy implementations of the ``SolutionRepository`` and ``ContextRepository`` ports
(``services/ports.py``). The ORM rows are imported under ``...Row`` names: the plain names belong to the
domain values these repositories return."""

from collections.abc import Collection, Sequence
from datetime import datetime
from typing import Any, cast

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from gtm_studio.db.models.solution import ContextSnapshot as SnapshotRow
from gtm_studio.db.models.solution import ContextSource as SourceRow
from gtm_studio.db.models.solution import Fact as FactRow
from gtm_studio.db.models.solution import FactVersion as FactVersionRow
from gtm_studio.db.models.solution import SnapshotFact as SnapshotFactRow
from gtm_studio.db.models.solution import Solution as SolutionRow
from gtm_studio.db.models.solution import SolutionOptionalAsset as OptionalAssetRow
from gtm_studio.domain.errors import ConflictError
from gtm_studio.domain.freshness import FactOrigin, FactRemoval
from gtm_studio.domain.solution import (
    PROFILE_SOURCE_KIND,
    ContextSource,
    ContextSourceKind,
    FactVersion,
    FactView,
    Snapshot,
    Solution,
    SourceRef,
    value_hash,
)

_IN_CHUNK = 400  # values per IN (...): well under SQLite's variable limit


class SqlSolutionRepository:
    """Reads and writes through the ``Session`` it is given. It flushes but never commits: the unit of
    work does."""

    def __init__(self, session: Session) -> None:
        self._session = session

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
        row = SolutionRow(
            name=name,
            description=description,
            created_by_user_id=created_by_user_id,
            launch_id=launch_id,
            aha_solution_id=aha_solution_id,
            aha_reference=aha_reference,
            created_at=at,
            updated_at=at,
        )
        self._session.add(row)
        self._flush_unique()
        return _solution(row)

    def get_many(self, solution_ids: Collection[str]) -> dict[str, Solution]:
        wanted = sorted(set(solution_ids))
        found: dict[str, Solution] = {}
        for start in range(0, len(wanted), _IN_CHUNK):
            chunk = wanted[start : start + _IN_CHUNK]
            for row in self._session.scalars(select(SolutionRow).where(SolutionRow.id.in_(chunk))):
                found[row.id] = _solution(row)
        return found

    def find_by_aha(self, solution_ids: Collection[str], references: Collection[str]) -> list[Solution]:
        found: dict[str, SolutionRow] = {}
        ids, refs = sorted(set(solution_ids)), sorted(set(references))
        for start in range(0, max(len(ids), len(refs)), _IN_CHUNK):
            chunk_ids, chunk_refs = ids[start : start + _IN_CHUNK], refs[start : start + _IN_CHUNK]
            conditions = []
            if chunk_ids:
                conditions.append(SolutionRow.aha_solution_id.in_(chunk_ids))
            if chunk_refs:
                conditions.append(SolutionRow.aha_reference.in_(chunk_refs))
            for row in self._session.scalars(select(SolutionRow).where(or_(*conditions))):
                found[row.id] = row
        return [_solution(found[key]) for key in sorted(found)]

    def set_aha_ids(
        self, solution_id: str, aha_solution_id: str, aha_reference: str, *, at: datetime
    ) -> Solution:
        row = self._session.get_one(SolutionRow, solution_id)
        row.aha_solution_id = aha_solution_id
        row.aha_reference = aha_reference
        row.updated_at = at
        self._flush_unique()
        return _solution(row)

    def _flush_unique(self) -> None:
        try:
            self._session.flush()
        except IntegrityError as exc:
            # Two imports met on one Aha! identifier: expected and retryable (ADR-0006).
            raise ConflictError(
                "the request clashed with another one made at the same moment: try again"
            ) from exc

    def get(self, solution_id: str) -> Solution | None:
        row = self._session.get(SolutionRow, solution_id)
        return _solution(row) if row is not None else None

    def list_all(self) -> list[Solution]:
        rows = self._session.scalars(
            select(SolutionRow).order_by(SolutionRow.created_at.desc(), SolutionRow.id)
        )
        return [_solution(row) for row in rows]

    def list_for_launches(self, launch_ids: Collection[str]) -> list[Solution]:
        wanted = sorted(set(launch_ids))
        found: list[SolutionRow] = []
        for start in range(0, len(wanted), _IN_CHUNK):
            chunk = wanted[start : start + _IN_CHUNK]
            found += self._session.scalars(select(SolutionRow).where(SolutionRow.launch_id.in_(chunk)))
        found.sort(key=lambda row: row.id)
        found.sort(key=lambda row: row.created_at, reverse=True)  # newest first, ties by ID (a stable sort)
        return [_solution(row) for row in found]

    def opted_in_assets_many(self, solution_ids: Collection[str]) -> dict[str, frozenset[str]]:
        wanted = sorted(set(solution_ids))
        chosen: dict[str, set[str]] = {}
        for start in range(0, len(wanted), _IN_CHUNK):
            chunk = wanted[start : start + _IN_CHUNK]
            rows = self._session.execute(
                select(OptionalAssetRow.solution_id, OptionalAssetRow.asset_key).where(
                    OptionalAssetRow.solution_id.in_(chunk), OptionalAssetRow.opted_in.is_(True)
                )
            )
            for solution_id, asset_key in rows:
                chosen.setdefault(solution_id, set()).add(asset_key)
        return {solution_id: frozenset(keys) for solution_id, keys in chosen.items()}

    def set_launch(self, solution_id: str, launch_id: str | None, *, at: datetime) -> Solution:
        row = self._session.get_one(SolutionRow, solution_id)
        row.launch_id = launch_id
        row.updated_at = at
        self._session.flush()
        return _solution(row)

    def set_tier(self, solution_id: str, tier_key: str, set_by_user_id: str, *, at: datetime) -> Solution:
        row = self._session.get_one(SolutionRow, solution_id)
        row.tier_key = tier_key
        row.tier_set_by_user_id = set_by_user_id
        row.tier_set_at = at
        row.updated_at = at
        self._session.flush()
        return _solution(row)

    def opted_in_assets(self, solution_id: str) -> list[str]:
        return list(
            self._session.scalars(
                select(OptionalAssetRow.asset_key)
                .where(OptionalAssetRow.solution_id == solution_id, OptionalAssetRow.opted_in.is_(True))
                .order_by(OptionalAssetRow.asset_key)
            )
        )

    def set_optional_asset(
        self, solution_id: str, asset_key: str, opted_in: bool, set_by_user_id: str, *, at: datetime
    ) -> None:
        row = self._session.scalar(
            select(OptionalAssetRow).where(
                OptionalAssetRow.solution_id == solution_id, OptionalAssetRow.asset_key == asset_key
            )
        )
        if row is None:
            self._session.add(
                OptionalAssetRow(
                    solution_id=solution_id,
                    asset_key=asset_key,
                    opted_in=opted_in,
                    set_by_user_id=set_by_user_id,
                    created_at=at,
                    updated_at=at,
                )
            )
        else:
            row.opted_in = opted_in
            row.set_by_user_id = set_by_user_id
            row.updated_at = at
        try:
            self._session.flush()
        except IntegrityError as exc:
            # Two first opt-ins for one asset met on the unique key: expected and retryable (ADR-0006).
            raise ConflictError(
                "the request clashed with another one made at the same moment: try again"
            ) from exc


class SqlContextRepository:
    """Sources, facts, versions and snapshots over one ``Session``. Flushes, never commits."""

    def __init__(self, session: Session) -> None:
        self._session = session

    # ---- sources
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
        # Removed sources keep their row, so the maximum covers them and a number is never reused.
        highest = self._session.scalar(
            select(func.max(SourceRow.seq)).where(SourceRow.solution_id == solution_id)
        )
        row = SourceRow(
            solution_id=solution_id,
            seq=(highest or 0) + 1,
            kind=kind,
            label=label,
            blob_key=blob_key,
            meta=meta,
            import_id=import_id,
            created_by_user_id=created_by_user_id,
            created_at=at,
        )
        self._session.add(row)
        self._session.flush()
        return _source(row)

    def get_source(self, solution_id: str, source_id: str) -> ContextSource | None:
        row = self._session.scalar(
            select(SourceRow).where(SourceRow.id == source_id, SourceRow.solution_id == solution_id)
        )
        return _source(row) if row is not None else None

    def find_live_source_by_blob(self, solution_id: str, blob_key: str) -> ContextSource | None:
        row = self._session.scalar(
            select(SourceRow)
            .where(
                SourceRow.solution_id == solution_id,
                SourceRow.blob_key == blob_key,
                SourceRow.removed_at.is_(None),
            )
            .order_by(SourceRow.seq)
            .limit(1)
        )
        return _source(row) if row is not None else None

    def find_live_source_by_kind(self, solution_id: str, kind: ContextSourceKind) -> ContextSource | None:
        row = self._session.scalar(
            select(SourceRow)
            .where(
                SourceRow.solution_id == solution_id, SourceRow.kind == kind, SourceRow.removed_at.is_(None)
            )
            .order_by(SourceRow.seq.desc())
            .limit(1)
        )
        return _source(row) if row is not None else None

    def mark_source_removed(self, source_id: str, removed_by_user_id: str | None, *, at: datetime) -> None:
        row = self._session.get_one(SourceRow, source_id)
        row.removed_at = at
        row.removed_by_user_id = removed_by_user_id
        self._session.flush()

    # ---- facts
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
        source = self._session.get(SourceRow, source_id)
        if source is None or source.solution_id != solution_id:
            raise ValueError("the source does not belong to this solution")
        digest = value_hash(value)
        fact = self._session.scalar(
            select(FactRow).where(FactRow.solution_id == solution_id, FactRow.keypath == keypath)
        )
        replaces: int | None = None
        if fact is None:
            fact = FactRow(solution_id=solution_id, keypath=keypath)
            self._session.add(fact)
            self._session.flush()
        else:
            # Compared with the version a reader sees now, not the latest row: a value supplied again after
            # its source was removed has to become visible again.
            current = self._visible_version(fact.id)
            if current is not None and not current.retired and current.value_hash == digest:
                return _fact_version(current), False
            replaces = current.version if current is not None else None
        highest = self._session.scalar(
            select(func.max(FactVersionRow.version)).where(FactVersionRow.fact_id == fact.id)
        )
        row = FactVersionRow(
            fact_id=fact.id,
            version=(highest or 0) + 1,
            source_id=source_id,
            label=label,
            value=value,
            value_hash=digest,
            context_key=context_key,
            confirmed=confirmed,
            replaces_version=replaces,
        )
        self._session.add(row)
        self._session.flush()
        return _fact_version(row), True

    def retire_fact(self, solution_id: str, keypath: str, *, source_id: str) -> FactVersion | None:
        source = self._session.get(SourceRow, source_id)
        if source is None or source.solution_id != solution_id:
            raise ValueError("the source does not belong to this solution")
        fact = self._session.scalar(
            select(FactRow).where(FactRow.solution_id == solution_id, FactRow.keypath == keypath)
        )
        if fact is None:
            return None
        current = self._visible_version(fact.id)
        if current is None or current.retired:
            return None
        highest = self._session.scalar(
            select(func.max(FactVersionRow.version)).where(FactVersionRow.fact_id == fact.id)
        )
        row = FactVersionRow(
            fact_id=fact.id,
            version=(highest or 0) + 1,
            source_id=source_id,
            label=current.label,  # the tombstone keeps the name the fact had, so a report can still show it
            value="",
            value_hash=value_hash(""),
            context_key=current.context_key,
            confirmed=True,
            retired=True,
            replaces_version=current.version,
        )
        self._session.add(row)
        self._session.flush()
        return _fact_version(row)

    def _visible_version(self, fact_id: str) -> FactVersionRow | None:
        """The version a reader sees now: the highest whose source is not removed (a tombstone included)."""
        return self._session.scalar(
            select(FactVersionRow)
            .join(SourceRow, SourceRow.id == FactVersionRow.source_id)
            .where(FactVersionRow.fact_id == fact_id, SourceRow.removed_at.is_(None))
            .order_by(FactVersionRow.version.desc())
            .limit(1)
        )

    def current_facts(self, solution_id: str) -> list[FactView]:
        newest = (
            select(FactVersionRow.fact_id.label("fact_id"), func.max(FactVersionRow.version).label("version"))
            .join(SourceRow, SourceRow.id == FactVersionRow.source_id)
            .join(FactRow, FactRow.id == FactVersionRow.fact_id)
            .where(FactRow.solution_id == solution_id, SourceRow.removed_at.is_(None))
            .group_by(FactVersionRow.fact_id)
            .subquery()
        )
        query = (
            _fact_views_query()
            .select_from(FactRow)
            .join(FactVersionRow, FactVersionRow.fact_id == FactRow.id)
            .join(
                newest,
                and_(newest.c.fact_id == FactVersionRow.fact_id, newest.c.version == FactVersionRow.version),
            )
            .join(SourceRow, SourceRow.id == FactVersionRow.source_id)
            .where(FactRow.solution_id == solution_id, FactVersionRow.retired.is_(False))
        )
        return self._views(query)

    def tagged_facts(self, solution_ids: Collection[str]) -> dict[str, list[FactView]]:
        wanted = sorted(set(solution_ids))
        found: dict[str, list[FactView]] = {}
        for start in range(0, len(wanted), _IN_CHUNK):
            chunk = wanted[start : start + _IN_CHUNK]
            # The same "current version" rule as ``current_facts``, over many solutions: the newest version
            # whose source is live, then (and only then) the filters on that version.
            newest = (
                select(
                    FactVersionRow.fact_id.label("fact_id"), func.max(FactVersionRow.version).label("version")
                )
                .join(SourceRow, SourceRow.id == FactVersionRow.source_id)
                .join(FactRow, FactRow.id == FactVersionRow.fact_id)
                .where(FactRow.solution_id.in_(chunk), SourceRow.removed_at.is_(None))
                .group_by(FactVersionRow.fact_id)
                .subquery()
            )
            query = (
                select(FactRow.solution_id, FactRow.keypath, FactVersionRow, SourceRow)
                .select_from(FactRow)
                .join(FactVersionRow, FactVersionRow.fact_id == FactRow.id)
                .join(
                    newest,
                    and_(
                        newest.c.fact_id == FactVersionRow.fact_id, newest.c.version == FactVersionRow.version
                    ),
                )
                .join(SourceRow, SourceRow.id == FactVersionRow.source_id)
                .where(
                    FactRow.solution_id.in_(chunk),
                    FactVersionRow.retired.is_(False),
                    FactVersionRow.context_key.is_not(None),
                    SourceRow.kind != PROFILE_SOURCE_KIND,
                )
                .order_by(SourceRow.seq, FactRow.keypath)
            )
            for solution_id, keypath, version, source in self._session.execute(query):
                found.setdefault(solution_id, []).append(_fact_view(keypath, version, source))
        return found

    def current_facts_many(self, solution_ids: Collection[str]) -> dict[str, list[FactView]]:
        wanted = sorted(set(solution_ids))
        found: dict[str, list[FactView]] = {}
        for start in range(0, len(wanted), _IN_CHUNK):
            chunk = wanted[start : start + _IN_CHUNK]
            newest = (
                select(
                    FactVersionRow.fact_id.label("fact_id"), func.max(FactVersionRow.version).label("version")
                )
                .join(SourceRow, SourceRow.id == FactVersionRow.source_id)
                .join(FactRow, FactRow.id == FactVersionRow.fact_id)
                .where(FactRow.solution_id.in_(chunk), SourceRow.removed_at.is_(None))
                .group_by(FactVersionRow.fact_id)
                .subquery()
            )
            query = (
                select(FactRow.solution_id, FactRow.keypath, FactVersionRow, SourceRow)
                .select_from(FactRow)
                .join(FactVersionRow, FactVersionRow.fact_id == FactRow.id)
                .join(
                    newest,
                    and_(
                        newest.c.fact_id == FactVersionRow.fact_id, newest.c.version == FactVersionRow.version
                    ),
                )
                .join(SourceRow, SourceRow.id == FactVersionRow.source_id)
                .where(FactRow.solution_id.in_(chunk), FactVersionRow.retired.is_(False))
                .order_by(SourceRow.seq, FactRow.keypath)
            )
            for solution_id, keypath, version, source in self._session.execute(query):
                found.setdefault(solution_id, []).append(_fact_view(keypath, version, source))
        return found

    def snapshot_facts_many(self, snapshot_ids: Collection[str]) -> dict[str, list[FactView]]:
        wanted = sorted(set(snapshot_ids))
        found: dict[str, list[FactView]] = {}
        for start in range(0, len(wanted), _IN_CHUNK):
            chunk = wanted[start : start + _IN_CHUNK]
            query = (
                select(SnapshotFactRow.snapshot_id, FactRow.keypath, FactVersionRow, SourceRow)
                .select_from(SnapshotFactRow)
                .join(FactVersionRow, FactVersionRow.id == SnapshotFactRow.fact_version_id)
                .join(FactRow, FactRow.id == FactVersionRow.fact_id)
                .join(SourceRow, SourceRow.id == FactVersionRow.source_id)
                .where(SnapshotFactRow.snapshot_id.in_(chunk))
                .order_by(SourceRow.seq, FactRow.keypath)
            )
            for snapshot_id, keypath, version, source in self._session.execute(query):
                found.setdefault(snapshot_id, []).append(_fact_view(keypath, version, source))
        return found

    def removals(
        self, solution_ids: Collection[str], keypaths: Collection[str]
    ) -> dict[tuple[str, str], FactRemoval]:
        wanted_keys = sorted(set(keypaths))
        wanted = sorted(set(solution_ids))
        if not wanted_keys:
            return {}
        rows: dict[tuple[str, str], list[tuple[FactVersionRow, SourceRow]]] = {}
        for start in range(0, len(wanted), _IN_CHUNK):
            chunk = wanted[start : start + _IN_CHUNK]
            for key_start in range(0, len(wanted_keys), _IN_CHUNK):
                key_chunk = wanted_keys[key_start : key_start + _IN_CHUNK]
                query = (
                    select(FactRow.solution_id, FactRow.keypath, FactVersionRow, SourceRow)
                    .select_from(FactRow)
                    .join(FactVersionRow, FactVersionRow.fact_id == FactRow.id)
                    .join(SourceRow, SourceRow.id == FactVersionRow.source_id)
                    .where(FactRow.solution_id.in_(chunk), FactRow.keypath.in_(key_chunk))
                )
                for solution_id, keypath, version, source in self._session.execute(query):
                    rows.setdefault((solution_id, keypath), []).append((version, source))
        found: dict[tuple[str, str], FactRemoval] = {}
        for key, versions in rows.items():
            live = [(v, s) for v, s in versions if s.removed_at is None]
            if live:
                top, source = max(live, key=lambda pair: pair[0].version)
                if top.retired:  # an import found the fact gone from its row
                    found[key] = FactRemoval(
                        top.id, FactOrigin(source.created_by_user_id, source.import_id, top.created_at)
                    )
                continue  # a live, non-tombstone version means the fact is still current: not removed
            # every source that supplied it was removed: the last removal is the event
            _, last = max(versions, key=lambda pair: (pair[1].removed_at, pair[1].id))
            found[key] = FactRemoval(
                f"removed:{last.id}", FactOrigin(last.removed_by_user_id, None, last.removed_at)
            )
        return found

    # ---- snapshots
    def get_snapshot(self, snapshot_id: str) -> Snapshot | None:
        row = self._session.get(SnapshotRow, snapshot_id)
        return _snapshot(row) if row is not None else None

    def find_snapshot(self, solution_id: str, content_hash: str) -> Snapshot | None:
        row = self._session.scalar(
            select(SnapshotRow).where(
                SnapshotRow.solution_id == solution_id, SnapshotRow.content_hash == content_hash
            )
        )
        return _snapshot(row) if row is not None else None

    def create_snapshot(self, solution_id: str, content_hash: str, facts: Sequence[FactView]) -> Snapshot:
        row = SnapshotRow(solution_id=solution_id, content_hash=content_hash)
        self._session.add(row)
        self._session.flush()
        for fact in facts:
            self._session.add(SnapshotFactRow(snapshot_id=row.id, fact_version_id=fact.version_id))
        self._session.flush()
        return _snapshot(row)

    def snapshot_facts(self, snapshot_id: str) -> list[FactView]:
        query = (
            _fact_views_query()
            .select_from(SnapshotFactRow)
            .join(FactVersionRow, FactVersionRow.id == SnapshotFactRow.fact_version_id)
            .join(FactRow, FactRow.id == FactVersionRow.fact_id)
            .join(SourceRow, SourceRow.id == FactVersionRow.source_id)
            .where(SnapshotFactRow.snapshot_id == snapshot_id)
        )
        return self._views(query)

    def _views(self, query: Select[str, FactVersionRow, SourceRow]) -> list[FactView]:
        ordered = query.order_by(SourceRow.seq, FactRow.keypath)
        return [
            _fact_view(keypath, version, source)
            for keypath, version, source in self._session.execute(ordered)
        ]


def _fact_views_query() -> Select[str, FactVersionRow, SourceRow]:
    return select(FactRow.keypath, FactVersionRow, SourceRow)


# ---- ORM row -> domain value
def _solution(row: SolutionRow) -> Solution:
    return Solution(
        id=row.id,
        name=row.name,
        description=row.description,
        tier_key=row.tier_key,
        tier_set_by_user_id=row.tier_set_by_user_id,
        tier_set_at=row.tier_set_at,
        created_by_user_id=row.created_by_user_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
        launch_id=row.launch_id,
        aha_solution_id=row.aha_solution_id,
        aha_reference=row.aha_reference,
    )


def _source(row: SourceRow) -> ContextSource:
    return ContextSource(
        id=row.id,
        solution_id=row.solution_id,
        seq=row.seq,
        kind=cast(ContextSourceKind, row.kind),
        label=row.label,
        blob_key=row.blob_key,
        meta=row.meta,
        created_by_user_id=row.created_by_user_id,
        created_at=row.created_at,
        removed_at=row.removed_at,
        removed_by_user_id=row.removed_by_user_id,
        import_id=row.import_id,
    )


def _fact_version(row: FactVersionRow) -> FactVersion:
    return FactVersion(
        id=row.id,
        fact_id=row.fact_id,
        version=row.version,
        source_id=row.source_id,
        label=row.label,
        value=row.value,
        value_hash=row.value_hash,
        context_key=row.context_key,
        confirmed=row.confirmed,
        created_at=row.created_at,
        retired=row.retired,
        replaces_version=row.replaces_version,
    )


def _fact_view(keypath: str, version: FactVersionRow, source: SourceRow) -> FactView:
    return FactView(
        keypath=keypath,
        label=version.label,
        value=version.value,
        value_hash=version.value_hash,
        version=version.version,
        version_id=version.id,
        context_key=version.context_key,
        confirmed=version.confirmed,
        source=SourceRef(
            id=source.id,
            kind=cast(ContextSourceKind, source.kind),
            label=source.label,
            seq=source.seq,
            created_by_user_id=source.created_by_user_id,
            import_id=source.import_id,
        ),
        created_at=version.created_at,
    )


def _snapshot(row: SnapshotRow) -> Snapshot:
    return Snapshot(
        id=row.id, solution_id=row.solution_id, content_hash=row.content_hash, created_at=row.created_at
    )
