"""Launches: a named container of solutions, with members and Aha! name aliases (ADR-0010). Pure: no IO.

A solution belongs to at most one launch. Access is by membership: an owner or an admin manages the
launch, every member works on its solutions according to their global roles, and a non-member sees nothing
(a 404, so the launch's existence is not revealed). A solution that is in no launch stays open, as it was
before launches existed.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from gtm_studio.domain.identity import ADMIN_ROLE, Actor

MemberRole = Literal["owner", "member"]
OWNER: MemberRole = "owner"
MEMBER: MemberRole = "member"
MEMBER_ROLES: tuple[MemberRole, ...] = (OWNER, MEMBER)

ALIAS_MAX_CHARS = 200

LAUNCH_ENTITY = "launch"  # audit_events.entity_type, and the entity_id is the launch's ID


@dataclass(frozen=True)
class Launch:
    id: str
    name: str
    description: str | None
    target_date: date | None
    created_by_user_id: str
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None = None
    archived_by_user_id: str | None = None

    @property
    def is_archived(self) -> bool:
        return self.archived_at is not None


@dataclass(frozen=True)
class LaunchMember:
    launch_id: str
    user_id: str
    role: MemberRole
    added_by_user_id: str | None
    created_at: datetime


@dataclass(frozen=True)
class LaunchAlias:
    """An Aha! value a person mapped to a launch, so the next import finds it by itself. ``normalized`` is
    unique across every launch (``launch_naming.normalize`` of ``aha_value``)."""

    id: str
    launch_id: str
    aha_value: str
    normalized: str
    created_by_user_id: str
    created_at: datetime


@dataclass(frozen=True)
class MemberView:
    """A member as a person reads them: the name and role labels come from the identity tables."""

    user_id: str
    display_name: str
    role_labels: tuple[str, ...]
    role: MemberRole


def can_access(actor: Actor, members: Iterable[LaunchMember]) -> bool:
    """True for an admin and for any member. Everyone else is a stranger to the launch."""
    return ADMIN_ROLE in actor.roles or any(member.user_id == actor.id for member in members)


def can_manage(actor: Actor, members: Iterable[LaunchMember]) -> bool:
    """True for an admin and for an owner: who may rename, archive, and change members and aliases."""
    return ADMIN_ROLE in actor.roles or any(
        member.user_id == actor.id and member.role == OWNER for member in members
    )
