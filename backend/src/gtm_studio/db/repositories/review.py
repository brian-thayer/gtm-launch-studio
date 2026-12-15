"""SQLAlchemy implementation of the ``ReviewRepository`` port (``services/ports.py``, S36). ORM rows are
imported under ``...Row`` names: the plain names belong to the domain values."""

from collections.abc import Collection
from datetime import datetime

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from gtm_studio.db.models.asset import Asset as AssetRow
from gtm_studio.db.models.asset import AssetVersion as AssetVersionRow
from gtm_studio.db.models.review import AssetReview as AssetReviewRow
from gtm_studio.db.repositories.contention import conflict_on_contention
from gtm_studio.domain.review import STATE_DECISIONS, Decision, ReviewRecord

_IN_CHUNK = 400  # values per IN (...): well under SQLite's variable limit


class SqlReviewRepository:
    """Flushes, never commits: the unit of work does."""

    def __init__(self, session: Session) -> None:
        self._session = session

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
        """Store the version's next decision (``seq`` n+1). Two reviewers deciding on one version at the same
        moment meet on the unique key, or on SQLite's write lock: the second gets a ``ConflictError`` (retry
        and see the first)."""
        last = self._session.scalar(
            select(func.max(AssetReviewRow.seq)).where(AssetReviewRow.asset_version_id == version_id)
        )
        row = AssetReviewRow(
            asset_version_id=version_id,
            seq=(last or 0) + 1,
            decision=decision.value,
            comment=comment,
            reviewer_user_id=reviewer_user_id,
            at=at,
            baseline_snapshot_id=baseline_snapshot_id,
            baseline_tier_key=baseline_tier_key,
        )
        with conflict_on_contention("someone else decided on this draft at the same moment: reload and look"):
            self._session.add(row)
            self._session.flush()
        number = self._session.scalar(select(AssetVersionRow.version).where(AssetVersionRow.id == version_id))
        return _record(row, number or 0)

    def latest_by_version(self, version_ids: Collection[str]) -> dict[str, ReviewRecord]:
        return self._latest(version_ids, kept=False)

    def latest_keeps(self, version_ids: Collection[str]) -> dict[str, ReviewRecord]:
        return self._latest(version_ids, kept=True)

    def _latest(self, version_ids: Collection[str], *, kept: bool) -> dict[str, ReviewRecord]:
        """The newest decision of each version: among the state decisions, or among the keeps."""
        wanted = sorted(set(version_ids))
        latest: dict[str, ReviewRecord] = {}
        if kept:
            which = AssetReviewRow.decision == Decision.KEEP_CURRENT.value
        else:
            which = AssetReviewRow.decision.in_([decision.value for decision in STATE_DECISIONS])
        for start in range(0, len(wanted), _IN_CHUNK):
            chunk = wanted[start : start + _IN_CHUNK]
            newest = (
                select(
                    AssetReviewRow.asset_version_id.label("version_id"),
                    func.max(AssetReviewRow.seq).label("seq"),
                )
                .where(AssetReviewRow.asset_version_id.in_(chunk), which)
                .group_by(AssetReviewRow.asset_version_id)
                .subquery()
            )
            rows = self._session.execute(
                select(AssetReviewRow, AssetVersionRow.version)
                .join(AssetVersionRow, AssetVersionRow.id == AssetReviewRow.asset_version_id)
                .join(
                    newest,
                    and_(
                        newest.c.version_id == AssetReviewRow.asset_version_id,
                        newest.c.seq == AssetReviewRow.seq,
                    ),
                )
            )
            for row, number in rows:
                latest[row.asset_version_id] = _record(row, number)
        return latest

    def history(self, solution_id: str, asset_key: str) -> list[ReviewRecord]:
        rows = self._session.execute(
            select(AssetReviewRow, AssetVersionRow.version)
            .join(AssetVersionRow, AssetVersionRow.id == AssetReviewRow.asset_version_id)
            .join(AssetRow, AssetRow.id == AssetVersionRow.asset_id)
            .where(AssetRow.solution_id == solution_id, AssetRow.asset_type_key == asset_key)
            .order_by(AssetVersionRow.version, AssetReviewRow.seq)
        )
        return [_record(row, number) for row, number in rows]


def _record(row: AssetReviewRow, version: int) -> ReviewRecord:
    return ReviewRecord(
        id=row.id,
        asset_version_id=row.asset_version_id,
        version=version,
        seq=row.seq,
        decision=Decision(row.decision),
        comment=row.comment,
        reviewer_user_id=row.reviewer_user_id,
        at=row.at,
        baseline_snapshot_id=row.baseline_snapshot_id,
        baseline_tier_key=row.baseline_tier_key,
    )
