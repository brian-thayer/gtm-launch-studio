"""Finding people: the member picker's user search (S16b). Read-only.

Any signed-in person may search. What they get is deliberately small: a name and role labels. The email is
for an administrator only (``user:admin``), and a search by anyone else matches names only, so the search
cannot be used to find out whether an address belongs to someone.
"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass

from gtm_studio.domain.identity import Actor, Permission
from gtm_studio.services.ports import UnitOfWork, UnitOfWorkFactory

DEFAULT_LIMIT = 20
MAX_LIMIT = 50
UNKNOWN_USER = "Unknown user"
"""What a screen shows for a person's name when the user row is gone."""


@dataclass(frozen=True)
class DirectoryEntry:
    id: str
    display_name: str
    role_labels: tuple[str, ...]
    email: str | None  # only for a person with ``user:admin``


def role_labels_by_key(uow: UnitOfWork) -> dict[str, str]:
    """Every role's label, by key, for ``labels_for``."""
    return {role.key: role.label for role in uow.identity.list_roles()}


def labels_for(role_keys: Collection[str], labels: Mapping[str, str]) -> tuple[str, ...]:
    """The labels of these roles, sorted. A role with no row is shown by its key."""
    return tuple(sorted(labels.get(key, key) for key in role_keys))


def role_names(role_keys: Collection[str], labels: Mapping[str, str]) -> str:
    """The roles' labels in one phrase for an error: "Product Marketing (PMM)" or "A or B or C"."""
    return " or ".join(labels_for(role_keys, labels))


class DirectoryService:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def search(self, actor: Actor, query: str = "", limit: int = DEFAULT_LIMIT) -> list[DirectoryEntry]:
        """Active users whose name contains ``query``, ordered by name, at most ``limit`` (1 to
        ``MAX_LIMIT``). Anyone with ``user:admin`` also matches, and sees, the email."""
        is_admin = Permission.USER_ADMIN in actor.permissions
        limit = max(1, min(limit, MAX_LIMIT))
        with self._uow_factory() as uow:
            users = uow.identity.search_active_users(query, by_email=is_admin, limit=limit)
            labels = role_labels_by_key(uow)
        return [
            DirectoryEntry(
                id=user.id,
                display_name=user.display_name,
                role_labels=labels_for(user.roles, labels),
                email=user.email if is_admin else None,
            )
            for user in users
        ]
