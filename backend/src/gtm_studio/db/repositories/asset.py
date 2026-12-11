"""SQLAlchemy implementation of the ``AssetRepository`` port (``services/ports.py``). ORM rows are imported
under ``...Row`` names: the plain names belong to the domain values."""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from gtm_studio.db.models.asset import Asset as AssetRow
from gtm_studio.db.models.asset import AssetVersion as AssetVersionRow
from gtm_studio.domain.asset import Asset, AssetVersionView, NewAssetVersion


class SqlAssetRepository:
    """Flushes, never commits: the unit of work does."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_or_create(self, solution_id: str, asset_type_key: str, *, at: datetime) -> Asset:
        row = self._session.scalar(
            select(AssetRow).where(
                AssetRow.solution_id == solution_id, AssetRow.asset_type_key == asset_type_key
            )
        )
        if row is None:
            row = AssetRow(solution_id=solution_id, asset_type_key=asset_type_key, created_at=at)
            self._session.add(row)
            self._session.flush()
        return _asset(row)

    def add_version(self, asset: Asset, new: NewAssetVersion, *, at: datetime) -> AssetVersionView:
        latest = self._session.scalar(
            select(func.max(AssetVersionRow.version)).where(AssetVersionRow.asset_id == asset.id)
        )
        row = AssetVersionRow(
            asset_id=asset.id,
            version=(latest or 0) + 1,
            snapshot_id=new.snapshot_id,
            snapshot_hash=new.snapshot_hash,
            catalog_version_hash=new.catalog_version_hash,
            tier_key=new.tier_key,
            content=new.content,
            rendered_md=new.rendered_md,
            manifest=new.manifest,
            checks=new.checks,
            missing_inputs=new.missing_inputs,
            llm_call_id=new.llm_call_id,
            created_by_user_id=new.created_by_user_id,
            aha_solution_id=new.aha_solution_id,
            aha_reference=new.aha_reference,
            created_at=at,
        )
        self._session.add(row)
        self._session.flush()
        return _version(row, asset)

    def list_versions(self, solution_id: str) -> list[AssetVersionView]:
        rows = self._session.execute(
            select(AssetVersionRow, AssetRow)
            .join(AssetRow, AssetRow.id == AssetVersionRow.asset_id)
            .where(AssetRow.solution_id == solution_id)
            .order_by(AssetRow.asset_type_key, AssetVersionRow.version)
        )
        return [_version(version, _asset(asset)) for version, asset in rows]

    def drafted_asset_keys(self, solution_id: str) -> set[str]:
        rows = self._session.scalars(
            select(AssetRow.asset_type_key)
            .join(AssetVersionRow, AssetVersionRow.asset_id == AssetRow.id)
            .where(AssetRow.solution_id == solution_id)
            .distinct()
        )
        return set(rows)

    def get_version(self, version_id: str) -> AssetVersionView | None:
        found = self._session.execute(
            select(AssetVersionRow, AssetRow)
            .join(AssetRow, AssetRow.id == AssetVersionRow.asset_id)
            .where(AssetVersionRow.id == version_id)
        ).first()
        return None if found is None else _version(found[0], _asset(found[1]))


def _asset(row: AssetRow) -> Asset:
    return Asset(
        id=row.id, solution_id=row.solution_id, asset_type_key=row.asset_type_key, created_at=row.created_at
    )


def _version(row: AssetVersionRow, asset: Asset) -> AssetVersionView:
    return AssetVersionView(
        id=row.id,
        asset_id=asset.id,
        solution_id=asset.solution_id,
        asset_type_key=asset.asset_type_key,
        version=row.version,
        snapshot_id=row.snapshot_id,
        snapshot_hash=row.snapshot_hash,
        catalog_version_hash=row.catalog_version_hash,
        tier_key=row.tier_key,
        content=row.content,
        rendered_md=row.rendered_md,
        manifest=row.manifest,
        checks=row.checks,
        missing_inputs=row.missing_inputs,
        llm_call_id=row.llm_call_id,
        created_by_user_id=row.created_by_user_id,
        created_at=row.created_at,
        aha_solution_id=row.aha_solution_id,
        aha_reference=row.aha_reference,
    )
