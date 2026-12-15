"""SQLAlchemy implementation of the ``DeferralRepository`` port (``services/ports.py``, S37)."""

from collections.abc import Collection
from datetime import datetime

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from gtm_studio.db.models.review import AssetDeferral as AssetDeferralRow
from gtm_studio.db.repositories.contention import conflict_on_contention
from gtm_studio.domain.freshness import DeferralRecord

_IN_CHUNK = 400  # values per IN (...): well under SQLite's variable limit


class SqlDeferralRepository:
    """Flushes, never commits: the unit of work does."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(
        self, version_id: str, fingerprint: str, reason: str, user_id: str, *, at: datetime
    ) -> DeferralRecord:
        """Store the version's next deferral (``seq`` n+1). Two people deferring one version at the same
        moment meet on the unique key: the second gets a ``ConflictError`` (reload and look)."""
        last = self._session.scalar(
            select(func.max(AssetDeferralRow.seq)).where(AssetDeferralRow.asset_version_id == version_id)
        )
        row = AssetDeferralRow(
            asset_version_id=version_id,
            seq=(last or 0) + 1,
            fingerprint=fingerprint,
            reason=reason,
            deferred_by_user_id=user_id,
            at=at,
        )
        with conflict_on_contention("someone else deferred this draft at the same moment: reload and look"):
            self._session.add(row)
            self._session.flush()
        return _record(row)

    def latest_by_version(self, version_ids: Collection[str]) -> dict[str, DeferralRecord]:
        wanted = sorted(set(version_ids))
        latest: dict[str, DeferralRecord] = {}
        for start in range(0, len(wanted), _IN_CHUNK):
            chunk = wanted[start : start + _IN_CHUNK]
            newest = (
                select(
                    AssetDeferralRow.asset_version_id.label("version_id"),
                    func.max(AssetDeferralRow.seq).label("seq"),
                )
                .where(AssetDeferralRow.asset_version_id.in_(chunk))
                .group_by(AssetDeferralRow.asset_version_id)
                .subquery()
            )
            rows = self._session.scalars(
                select(AssetDeferralRow).join(
                    newest,
                    and_(
                        newest.c.version_id == AssetDeferralRow.asset_version_id,
                        newest.c.seq == AssetDeferralRow.seq,
                    ),
                )
            )
            for row in rows:
                latest[row.asset_version_id] = _record(row)
        return latest

    def history(self, version_id: str) -> list[DeferralRecord]:
        rows = self._session.scalars(
            select(AssetDeferralRow)
            .where(AssetDeferralRow.asset_version_id == version_id)
            .order_by(AssetDeferralRow.seq)
        )
        return [_record(row) for row in rows]


def _record(row: AssetDeferralRow) -> DeferralRecord:
    return DeferralRecord(
        id=row.id,
        asset_version_id=row.asset_version_id,
        seq=row.seq,
        fingerprint=row.fingerprint,
        reason=row.reason,
        deferred_by_user_id=row.deferred_by_user_id,
        at=row.at,
    )
