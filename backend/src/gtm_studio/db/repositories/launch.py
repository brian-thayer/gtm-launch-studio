"""SQLAlchemy implementation of the ``LaunchRepository`` port (``services/ports.py``). The ORM rows are
imported under ``...Row`` names: the plain names belong to the domain values these methods return."""

from datetime import date, datetime
from typing import cast

from sqlalchemy import case, delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from gtm_studio.db.models.launch import Launch as LaunchRow
from gtm_studio.db.models.launch import LaunchAlias as AliasRow
from gtm_studio.db.models.launch import LaunchMember as MemberRow
from gtm_studio.domain.errors import ConflictError
from gtm_studio.domain.launch import OWNER, Launch, LaunchAlias, LaunchMember, MemberRole

_CLASH = "the request clashed with another one made at the same moment: try again"


class SqlLaunchRepository:
    """Reads and writes through the ``Session`` it is given. It flushes but never commits: the unit of
    work does."""

    def __init__(self, session: Session) -> None:
        self._session = session

    # ---- launches
    def create(
        self,
        name: str,
        description: str | None,
        target_date: date | None,
        created_by_user_id: str,
        *,
        at: datetime,
    ) -> Launch:
        row = LaunchRow(
            name=name,
            description=description,
            target_date=target_date.isoformat() if target_date is not None else None,
            created_by_user_id=created_by_user_id,
            created_at=at,
            updated_at=at,
        )
        self._session.add(row)
        self._session.flush()
        return _launch(row)

    def get(self, launch_id: str) -> Launch | None:
        row = self._session.get(LaunchRow, launch_id)
        return _launch(row) if row is not None else None

    def list_all(self, *, include_archived: bool = False) -> list[Launch]:
        query = select(LaunchRow).order_by(LaunchRow.created_at.desc(), LaunchRow.id)
        if not include_archived:
            query = query.where(LaunchRow.archived_at.is_(None))
        return [_launch(row) for row in self._session.scalars(query)]

    def list_for_user(self, user_id: str, *, include_archived: bool = False) -> list[Launch]:
        query = (
            select(LaunchRow)
            .join(MemberRow, MemberRow.launch_id == LaunchRow.id)
            .where(MemberRow.user_id == user_id)
            .order_by(LaunchRow.created_at.desc(), LaunchRow.id)
        )
        if not include_archived:
            query = query.where(LaunchRow.archived_at.is_(None))
        return [_launch(row) for row in self._session.scalars(query)]

    def rename(self, launch_id: str, name: str, *, at: datetime) -> Launch:
        row = self._session.get_one(LaunchRow, launch_id)
        row.name = name
        row.updated_at = at
        self._session.flush()
        return _launch(row)

    def archive(self, launch_id: str, archived_by_user_id: str, *, at: datetime) -> Launch:
        row = self._session.get_one(LaunchRow, launch_id)
        row.archived_at = at
        row.archived_by_user_id = archived_by_user_id
        row.updated_at = at
        self._session.flush()
        return _launch(row)

    # ---- members
    def members(self, launch_id: str) -> list[LaunchMember]:
        owners_first = case((MemberRow.role == OWNER, 0), else_=1)
        rows = self._session.scalars(
            select(MemberRow)
            .where(MemberRow.launch_id == launch_id)
            .order_by(owners_first, MemberRow.created_at, MemberRow.user_id)
        )
        return [_member(row) for row in rows]

    def member_launch_ids(self, user_id: str) -> set[str]:
        return set(self._session.scalars(select(MemberRow.launch_id).where(MemberRow.user_id == user_id)))

    def put_member(
        self, launch_id: str, user_id: str, role: MemberRole, added_by_user_id: str, *, at: datetime
    ) -> LaunchMember:
        row = self._session.scalar(
            select(MemberRow).where(MemberRow.launch_id == launch_id, MemberRow.user_id == user_id)
        )
        if row is None:
            row = MemberRow(
                launch_id=launch_id,
                user_id=user_id,
                role=role,
                added_by_user_id=added_by_user_id,
                created_at=at,
            )
            self._session.add(row)
        else:
            row.role = role
        try:
            self._session.flush()
        except IntegrityError as exc:  # two first additions of one person met on the unique key
            raise ConflictError(_CLASH) from exc
        return _member(row)

    def remove_member(self, launch_id: str, user_id: str) -> None:
        self._session.execute(
            delete(MemberRow).where(MemberRow.launch_id == launch_id, MemberRow.user_id == user_id)
        )
        self._session.flush()

    # ---- aliases
    def aliases(self, launch_id: str) -> list[LaunchAlias]:
        rows = self._session.scalars(
            select(AliasRow).where(AliasRow.launch_id == launch_id).order_by(AliasRow.aha_value, AliasRow.id)
        )
        return [_alias(row) for row in rows]

    def all_aliases(self) -> list[LaunchAlias]:
        return [_alias(row) for row in self._session.scalars(select(AliasRow).order_by(AliasRow.id))]

    def find_alias(self, normalized: str) -> LaunchAlias | None:
        row = self._session.scalar(select(AliasRow).where(AliasRow.normalized == normalized))
        return _alias(row) if row is not None else None

    def get_alias(self, launch_id: str, alias_id: str) -> LaunchAlias | None:
        row = self._session.scalar(
            select(AliasRow).where(AliasRow.id == alias_id, AliasRow.launch_id == launch_id)
        )
        return _alias(row) if row is not None else None

    def add_alias(
        self,
        launch_id: str,
        aha_value: str,
        normalized: str,
        created_by_user_id: str,
        *,
        at: datetime,
    ) -> LaunchAlias:
        row = AliasRow(
            launch_id=launch_id,
            aha_value=aha_value,
            normalized=normalized,
            created_by_user_id=created_by_user_id,
            created_at=at,
        )
        self._session.add(row)
        try:
            self._session.flush()
        except IntegrityError as exc:
            raise ConflictError(_CLASH) from exc
        return _alias(row)

    def remove_alias(self, alias_id: str) -> None:
        self._session.execute(delete(AliasRow).where(AliasRow.id == alias_id))
        self._session.flush()


# ---- ORM row -> domain value
def _launch(row: LaunchRow) -> Launch:
    return Launch(
        id=row.id,
        name=row.name,
        description=row.description,
        target_date=date.fromisoformat(row.target_date) if row.target_date else None,
        created_by_user_id=row.created_by_user_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
        archived_at=row.archived_at,
        archived_by_user_id=row.archived_by_user_id,
    )


def _member(row: MemberRow) -> LaunchMember:
    return LaunchMember(
        launch_id=row.launch_id,
        user_id=row.user_id,
        role=cast(MemberRole, row.role),
        added_by_user_id=row.added_by_user_id,
        created_at=row.created_at,
    )


def _alias(row: AliasRow) -> LaunchAlias:
    return LaunchAlias(
        id=row.id,
        launch_id=row.launch_id,
        aha_value=row.aha_value,
        normalized=row.normalized,
        created_by_user_id=row.created_by_user_id,
        created_at=row.created_at,
    )
