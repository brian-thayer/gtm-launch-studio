"""Launches: a team's container of solutions, with members, access and Aha! name aliases (S16b, ADR-0010).

**Access is by membership and is enforced here, never in a router or the UI** (invariant 4's neighbour).
``LaunchAccess.require`` is called wherever a service loads a solution for a person: a solution in no launch
is open as before, a member works on it according to their global roles, and a stranger gets the same
``NotFoundError`` as for a solution that doesn't exist. An admin is always allowed. Managing a launch (its
name, members and aliases, and moving solutions in or out) needs an owner or an admin.

A launch name that breaks the naming pattern only earns a warning (``domain/launch_naming.py``); a name or an
alias another launch already holds is refused, because an import must have one answer. Every change is
audited in the unit of work that makes it, with entity ``launch`` (or ``solution`` for a move).
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, datetime

from gtm_studio.domain.audit import AuditAction
from gtm_studio.domain.clock import utcnow
from gtm_studio.domain.errors import ConflictError, InvalidInputError, NotFoundError, NotPermittedError
from gtm_studio.domain.identity import ADMIN_ROLE, Actor, Permission
from gtm_studio.domain.launch import (
    ALIAS_MAX_CHARS,
    LAUNCH_ENTITY,
    MEMBER_ROLES,
    OWNER,
    Launch,
    LaunchAlias,
    LaunchMember,
    MemberRole,
    MemberView,
    can_access,
    can_manage,
)
from gtm_studio.domain.launch_naming import NameWarning, NamingRules, name_warnings, normalize
from gtm_studio.domain.solution import (
    SOLUTION_ENTITY,
    Solution,
    clean_name_and_description,
)
from gtm_studio.services.directory import labels_for, role_labels_by_key
from gtm_studio.services.ports import UnitOfWork, UnitOfWorkFactory

NO_LAUNCH = "no such launch"
_NOT_A_WRITER = "you may not change launches or their solutions"
_NOT_A_MANAGER = "only an owner of the launch or an admin may do that"


class LaunchAccess:
    """Who may see and manage a launch and its solutions. Every method runs inside the caller's unit of
    work, so the check and the change that follows it see the same membership."""

    @staticmethod
    def require(uow: UnitOfWork, actor: Actor | None, solution: Solution) -> None:
        """``NotFoundError`` ("no such solution") when ``solution`` is in a launch ``actor`` isn't a member
        of. Nothing for a solution in no launch, for an admin, and for ``actor=None`` (a background job or
        the command line, which act as the system)."""
        if actor is None or solution.launch_id is None or ADMIN_ROLE in actor.roles:
            return
        if not can_access(actor, uow.launches.members(solution.launch_id)):
            raise NotFoundError("no such solution")

    @staticmethod
    def visible(uow: UnitOfWork, actor: Actor, solutions: Iterable[Solution]) -> list[Solution]:
        """The solutions ``actor`` may see: those in no launch and those in a launch they belong to (an admin
        sees every one). The order is kept."""
        if ADMIN_ROLE in actor.roles:
            return list(solutions)
        mine = uow.launches.member_launch_ids(actor.id)
        return [s for s in solutions if s.launch_id is None or s.launch_id in mine]

    @staticmethod
    def require_launch(uow: UnitOfWork, actor: Actor, launch_id: str) -> tuple[Launch, list[LaunchMember]]:
        """The launch and its members, for a member or an admin. ``NotFoundError`` for an unknown launch and
        for one ``actor`` isn't in: the answer doesn't tell the two apart."""
        launch = uow.launches.get(launch_id)
        members = uow.launches.members(launch_id) if launch is not None else []
        if launch is None or not can_access(actor, members):
            raise NotFoundError(NO_LAUNCH)
        return launch, members

    @staticmethod
    def require_manage(uow: UnitOfWork, actor: Actor, launch_id: str) -> tuple[Launch, list[LaunchMember]]:
        """Like ``require_launch``, and ``NotPermittedError`` for a member who is not an owner."""
        launch, members = LaunchAccess.require_launch(uow, actor, launch_id)
        if not can_manage(actor, members):
            raise NotPermittedError(_NOT_A_MANAGER)
        return launch, members


@dataclass(frozen=True)
class LaunchDetail:
    launch: Launch
    members: tuple[MemberView, ...]
    aliases: tuple[LaunchAlias, ...]
    name_warnings: tuple[NameWarning, ...]


class LaunchService:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        rules: NamingRules,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._uow_factory = uow_factory
        self._rules = rules
        self._clock = clock

    # ------------------------------------------------------------------ launches
    def create(
        self,
        actor: Actor,
        name: str,
        description: str | None = None,
        target_date: date | None = None,
    ) -> tuple[Launch, list[NameWarning]]:
        """A new launch, owned by ``actor``. A name that breaks the naming pattern, is a value that isn't a
        launch or resembles another launch comes back as a warning and the launch is still made.

        ``NotPermittedError`` without ``context:write``. ``InvalidInputError`` for an empty or over-long name
        or description. ``ConflictError`` for a name another live launch already has, or one that is another
        launch's Aha! alias (an import couldn't tell which is meant)."""
        _require_writer(actor)
        with self._uow_factory() as uow:
            return create_launch_in(uow, actor, name, description, target_date, self._rules, self._clock())

    def rename(self, actor: Actor, launch_id: str, name: str) -> list[NameWarning]:
        """Rename the launch (an owner or an admin). Returns the warnings for the new name. The same name
        changes and audits nothing. Errors as ``create``, plus ``NotFoundError`` for an unknown launch or one
        ``actor`` isn't in, and ``NotPermittedError`` for a member who isn't an owner."""
        _require_writer(actor)
        name, _ = clean_name_and_description(name, None)
        with self._uow_factory() as uow:
            launch, _members = LaunchAccess.require_manage(uow, actor, launch_id)
            live = uow.launches.list_all()
            aliases = uow.launches.all_aliases()
            if launch.name != name:
                _refuse_taken(name, live, aliases, own_id=launch_id)
                uow.launches.rename(launch_id, name, at=self._clock())
                uow.audit.record(
                    actor,
                    AuditAction.LAUNCH_RENAMED,
                    LAUNCH_ENTITY,
                    launch_id,
                    details={"old_name": launch.name, "new_name": name},
                    before={"name": launch.name},
                    after={"name": name},
                )
            return name_warnings(name, live, aliases, self._rules, own_id=launch_id)

    def archive(self, actor: Actor, launch_id: str) -> Launch:
        """Archive the launch (an owner or an admin): it leaves the default list and its solutions stay.
        Archiving an archived launch changes and audits nothing."""
        _require_writer(actor)
        with self._uow_factory() as uow:
            launch, _members = LaunchAccess.require_manage(uow, actor, launch_id)
            if launch.is_archived:
                return launch
            archived = uow.launches.archive(launch_id, actor.id, at=self._clock())
            uow.audit.record(actor, AuditAction.LAUNCH_ARCHIVED, LAUNCH_ENTITY, launch_id)
        return archived

    def list_for_actor(self, actor: Actor, *, include_archived: bool = False) -> list[Launch]:
        """The launches ``actor`` belongs to, newest first; an admin sees every launch. Archived launches only
        when asked for."""
        with self._uow_factory() as uow:
            if ADMIN_ROLE in actor.roles:
                return uow.launches.list_all(include_archived=include_archived)
            return uow.launches.list_for_user(actor.id, include_archived=include_archived)

    def get(self, actor: Actor, launch_id: str) -> LaunchDetail:
        """The launch with its members, aliases and name warnings. ``NotFoundError`` for an unknown launch
        and for one ``actor`` isn't a member of (an admin may read any)."""
        with self._uow_factory() as uow:
            launch, members = LaunchAccess.require_launch(uow, actor, launch_id)
            labels = role_labels_by_key(uow)
            views = tuple(_member_view(uow, member, labels) for member in members)
            aliases = tuple(uow.launches.aliases(launch_id))
            warnings = name_warnings(
                launch.name,
                uow.launches.list_all(),
                uow.launches.all_aliases(),
                self._rules,
                own_id=launch_id,
            )
        return LaunchDetail(launch, views, aliases, tuple(warnings))

    # ------------------------------------------------------------------ members
    def add_member(self, actor: Actor, launch_id: str, user_id: str, role: MemberRole) -> MemberView:
        """Add an active user to the launch, or change the role of one who is already in it (an owner or an
        admin). Choosing the role they already have changes and audits nothing. ``InvalidInputError`` for an
        unknown role or a user who doesn't exist or is inactive; ``ConflictError`` when it would leave the
        launch with no owner."""
        _require_writer(actor)
        if role not in MEMBER_ROLES:
            raise InvalidInputError("unknown member role")
        with self._uow_factory() as uow:
            _launch, members = LaunchAccess.require_manage(uow, actor, launch_id)
            user = uow.identity.get_user(user_id)
            if user is None or not user.is_active:
                raise InvalidInputError("no such user")
            current = next((member for member in members if member.user_id == user_id), None)
            if current is not None and current.role == role:
                return _member_view(uow, current, role_labels_by_key(uow))
            if current is not None and current.role == OWNER and _owner_count(members) == 1:
                raise ConflictError(_LAST_OWNER)
            member = uow.launches.put_member(launch_id, user_id, role, actor.id, at=self._clock())
            uow.audit.record(
                actor,
                AuditAction.LAUNCH_MEMBER_ADDED,
                LAUNCH_ENTITY,
                launch_id,
                details={
                    "user_id": user_id,
                    "role": role,
                    "previous_role": current.role if current else None,
                },
            )
            return _member_view(uow, member, role_labels_by_key(uow))

    def remove_member(self, actor: Actor, launch_id: str, user_id: str) -> None:
        """Take a member out of the launch (an owner or an admin). ``NotFoundError`` when they aren't in it;
        ``ConflictError`` for the last owner, who can't be removed."""
        _require_writer(actor)
        with self._uow_factory() as uow:
            _launch, members = LaunchAccess.require_manage(uow, actor, launch_id)
            current = next((member for member in members if member.user_id == user_id), None)
            if current is None:
                raise NotFoundError("no such member")
            if current.role == OWNER and _owner_count(members) == 1:
                raise ConflictError(_LAST_OWNER)
            uow.launches.remove_member(launch_id, user_id)
            uow.audit.record(
                actor,
                AuditAction.LAUNCH_MEMBER_REMOVED,
                LAUNCH_ENTITY,
                launch_id,
                details={"user_id": user_id, "role": current.role},
            )

    # ------------------------------------------------------------------ Aha! aliases
    def add_alias(self, actor: Actor, launch_id: str, aha_value: str) -> LaunchAlias:
        """Save an Aha! value as another name for the launch, so the next import maps it by itself (an owner
        or an admin). Saving one the launch already has returns it and audits nothing. ``ConflictError`` when
        its normalised form is already another launch's alias or name. ``InvalidInputError`` for an empty or
        over-long value."""
        _require_writer(actor)
        with self._uow_factory() as uow:
            return add_alias_in(uow, actor, launch_id, aha_value, self._clock())

    def remove_alias(self, actor: Actor, launch_id: str, alias_id: str) -> None:
        """Forget an alias (an owner or an admin). ``NotFoundError`` when the launch has no such alias."""
        _require_writer(actor)
        with self._uow_factory() as uow:
            LaunchAccess.require_manage(uow, actor, launch_id)
            alias = uow.launches.get_alias(launch_id, alias_id)
            if alias is None:
                raise NotFoundError("no such alias")
            uow.launches.remove_alias(alias_id)
            uow.audit.record(
                actor,
                AuditAction.LAUNCH_ALIAS_REMOVED,
                LAUNCH_ENTITY,
                launch_id,
                details={"alias_id": alias_id, "aha_value": alias.aha_value},
            )

    # ------------------------------------------------------------------ solutions
    def create_solution_in(
        self, actor: Actor, launch_id: str, name: str, description: str | None = None
    ) -> Solution:
        """A new solution with no tier and no context, inside the launch (any member with ``context:write``).
        Audited as ``solution.created``, with the launch in its details."""
        _require_writer(actor)
        name, description = clean_name_and_description(name, description)
        with self._uow_factory() as uow:
            LaunchAccess.require_launch(uow, actor, launch_id)
            solution = uow.solutions.create(
                name, description, actor.id, at=self._clock(), launch_id=launch_id
            )
            uow.audit.record(
                actor,
                AuditAction.SOLUTION_CREATED,
                SOLUTION_ENTITY,
                solution.id,
                details={"name": solution.name, "launch_id": launch_id},
            )
        return solution

    def move_solution(self, actor: Actor, solution_id: str, launch_id: str | None) -> Solution:
        """Put a solution in a launch, take it out (``launch_id`` None) or move it between two. It needs
        ``context:write`` and manage rights (owner or admin) on every launch it leaves or enters. Moving it to
        where it already is changes and audits nothing. ``NotFoundError`` for an unknown solution or launch,
        or one ``actor`` may not see; ``NotPermittedError`` for a member who isn't an owner."""
        _require_writer(actor)
        with self._uow_factory() as uow:
            solution = uow.solutions.get(solution_id)
            if solution is None:
                raise NotFoundError("no such solution")
            return move_solution_in(uow, actor, solution, launch_id, self._clock())


# The steps below run inside the caller's unit of work, so another service (the Aha! import) can do them in
# one transaction with its own writes. The caller has already checked ``context:write`` (``_require_writer``).
def create_launch_in(
    uow: UnitOfWork,
    actor: Actor,
    name: str,
    description: str | None,
    target_date: date | None,
    rules: NamingRules,
    now: datetime,
) -> tuple[Launch, list[NameWarning]]:
    """``LaunchService.create`` inside ``uow``: the launch (owned by ``actor``) and its naming warnings."""
    name, description = clean_name_and_description(name, description)
    live = uow.launches.list_all()
    aliases = uow.launches.all_aliases()
    _refuse_taken(name, live, aliases)
    launch = uow.launches.create(name, description, target_date, actor.id, at=now)
    uow.launches.put_member(launch.id, actor.id, OWNER, actor.id, at=now)
    uow.audit.record(
        actor,
        AuditAction.LAUNCH_CREATED,
        LAUNCH_ENTITY,
        launch.id,
        details={"name": launch.name, "target_date": target_date.isoformat() if target_date else None},
    )
    return launch, name_warnings(name, live, aliases, rules)


def add_alias_in(uow: UnitOfWork, actor: Actor, launch_id: str, aha_value: str, now: datetime) -> LaunchAlias:
    """``LaunchService.add_alias`` inside ``uow``."""
    value = aha_value.strip()
    normalized = normalize(value)
    if not normalized:
        raise InvalidInputError("the value is empty")
    if len(value) > ALIAS_MAX_CHARS or len(normalized) > ALIAS_MAX_CHARS:  # NFKC can lengthen a value
        raise InvalidInputError(f"the value is longer than {ALIAS_MAX_CHARS} characters")
    LaunchAccess.require_manage(uow, actor, launch_id)
    existing = uow.launches.find_alias(normalized)
    if existing is not None:
        if existing.launch_id == launch_id:
            return existing
        raise ConflictError("that value is already an alias of another launch")
    if any(normalize(other.name) == normalized for other in uow.launches.list_all() if other.id != launch_id):
        raise ConflictError("that value is the name of another launch")
    alias = uow.launches.add_alias(launch_id, value, normalized, actor.id, at=now)
    uow.audit.record(
        actor,
        AuditAction.LAUNCH_ALIAS_ADDED,
        LAUNCH_ENTITY,
        launch_id,
        details={"alias_id": alias.id, "aha_value": alias.aha_value},
    )
    return alias


def may_move(uow: UnitOfWork, actor: Actor, solution: Solution, launch_id: str | None) -> bool:
    """Whether ``actor`` may put ``solution`` in ``launch_id``: the rules of ``move_solution_in`` as a yes or
    no, for a caller that would rather skip a row than fail a whole import."""
    if solution.launch_id == launch_id:
        return True
    for needed in (solution.launch_id, launch_id):
        if needed is None:
            continue
        launch = uow.launches.get(needed)
        if launch is None or not can_manage(actor, uow.launches.members(needed)):
            return False
    return True


def move_solution_in(
    uow: UnitOfWork, actor: Actor, solution: Solution, launch_id: str | None, now: datetime
) -> Solution:
    """``LaunchService.move_solution`` inside ``uow``, for a solution the caller has loaded."""
    LaunchAccess.require(uow, actor, solution)
    if solution.launch_id == launch_id:
        return solution
    if solution.launch_id is not None:
        LaunchAccess.require_manage(uow, actor, solution.launch_id)
    if launch_id is not None:
        LaunchAccess.require_manage(uow, actor, launch_id)
    moved = uow.solutions.set_launch(solution.id, launch_id, at=now)
    uow.audit.record(
        actor,
        AuditAction.SOLUTION_MOVED,
        SOLUTION_ENTITY,
        solution.id,
        details={"from_launch_id": solution.launch_id, "to_launch_id": launch_id},
        before={"launch_id": solution.launch_id},
        after={"launch_id": launch_id},
    )
    return moved


_LAST_OWNER = "a launch needs an owner: make someone else an owner first"


def _require_writer(actor: Actor) -> None:
    """The service checks the permission as well as the route (invariant 3)."""
    if Permission.CONTEXT_WRITE not in actor.permissions:
        raise NotPermittedError(_NOT_A_WRITER)


def _refuse_taken(
    name: str, live: Iterable[Launch], aliases: Iterable[LaunchAlias], *, own_id: str | None = None
) -> None:
    """``ConflictError`` when ``name`` (normalised) is a live launch's name or one of their aliases: an import
    must have one answer. A launch's own name and aliases don't count against it."""
    wanted = normalize(name)
    others = [launch for launch in live if launch.id != own_id]
    if any(normalize(launch.name) == wanted for launch in others):
        raise ConflictError("a launch with this name already exists")
    other_ids = {launch.id for launch in others}
    if any(alias.normalized == wanted and alias.launch_id in other_ids for alias in aliases):
        raise ConflictError("that name is an Aha! alias of another launch")


def _owner_count(members: Iterable[LaunchMember]) -> int:
    return sum(1 for member in members if member.role == OWNER)


def _member_view(uow: UnitOfWork, member: LaunchMember, labels: dict[str, str]) -> MemberView:
    user = uow.identity.get_user(member.user_id)
    return MemberView(
        user_id=member.user_id,
        display_name=user.display_name if user is not None else "Unknown user",
        role_labels=labels_for(user.roles, labels) if user is not None else (),
        role=member.role,
    )
