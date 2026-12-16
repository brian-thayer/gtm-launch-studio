"""Seed the team launch of the demo story (S46a): import the demo export as one person, put the team on
each launch, set three tiers and, when asked, queue the drafts.

It calls the same services the API does, as real users, so every change is audited with a real actor
(invariant 3) and the same permissions apply. It never calls a model: ``draft`` only queues jobs, and a worker
writes them (invariant 8). Running it again changes nothing: a group that names a launch goes to that launch,
a row matches its solution by Aha! Solution ID, a member already on the team is left alone and a tier already
set is not set again.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

from gtm_studio.domain.aha_launch import (
    MAX_PAGE_SIZE,
    GroupChoice,
    LaunchImportRequest,
    LaunchPreview,
    RowChoice,
)
from gtm_studio.domain.demo import DemoStory
from gtm_studio.domain.errors import InvalidInputError, NotFoundError, NotPermittedError
from gtm_studio.domain.identity import Actor
from gtm_studio.domain.launch import MEMBER, can_manage
from gtm_studio.domain.review import can_set_tier
from gtm_studio.domain.solution import Solution
from gtm_studio.services.aha import AhaImportService
from gtm_studio.services.catalog import CatalogService
from gtm_studio.services.jobs import JobService
from gtm_studio.services.launches import LaunchService
from gtm_studio.services.ports import UnitOfWorkFactory
from gtm_studio.services.solutions import SolutionService

NO_TIER_SETTER = (
    "nobody in the story may set a tier: add a person with the approver role of the asset that decides the "
    "tier to config/demo_launch.yaml"
)


@dataclass(frozen=True)
class DemoSeeded:
    """What a run did. A second run reports zeros for everything it did not change."""

    launches: tuple[str, ...]  # the names of the launches the file's solutions are in
    launches_created: int
    solutions_imported: int  # rows the import wrote or matched, by Aha! Solution ID
    rows_skipped: int  # rows the import skipped: a group set to skip, such as a backlog value
    # (a row the app blocks is never sent, so it is not counted here: it is named in `warnings`)
    members_added: int
    tiers_set: int
    jobs_queued: int
    warnings: tuple[str, ...] = field(default=())


@dataclass(frozen=True)
class _Tiered:
    solution_ids: list[str]  # the solutions that have the tier the story gives them
    set_now: int  # how many of those this run set


class DemoLaunchSeeder:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        catalog: CatalogService,
        imports: AhaImportService,
        launches: LaunchService,
        solutions: SolutionService,
        jobs: JobService,
    ) -> None:
        self._uow_factory = uow_factory
        self._catalog = catalog
        self._imports = imports
        self._launches = launches
        self._solutions = solutions
        self._jobs = jobs

    def seed(self, story: DemoStory, filename: str, data: bytes, *, draft: bool = False) -> DemoSeeded:
        """Import ``data`` (an Aha! export) as the story's importer, then add the team, set the tiers and,
        with ``draft``, queue every plannable asset that has no draft for each solution that has a tier.
        ``NotFoundError`` for a person the story names who is not a user (seed the dev users first).
        ``InvalidInputError`` before anything is written when the story gives tiers and nobody in it may set
        one, and when the import would touch a launch that is not the demo's own (see
        ``_refuse_launches_that_are_not_the_demos``): one the importer can't manage, or one that holds
        solutions that are not in the export."""
        importer = self._actor(story.importer_email)
        members = [self._actor(email) for email in story.member_emails]
        setter = self._tier_setter([importer, *members]) if story.tier_ranks else None
        warnings: list[str] = []

        # ---- the import: each group goes where the preview's default sends it (an existing launch by name
        # or alias, a new launch named from the file, or nowhere for a backlog value).
        preview = self._imports.launch_preview(importer, filename, data, page_size=MAX_PAGE_SIZE)
        if preview.total_rows > len(preview.rows):
            raise InvalidInputError(
                f"the export has more than {MAX_PAGE_SIZE} rows: the demo seed reads one page"
            )
        waiting = [group.aha_value for group in preview.groups if group.needs_choice]
        if waiting:
            warnings.append(f"left out, because a person has to choose its launch: {', '.join(waiting)}")
        blocked = [row for row in preview.rows if row.blocked_reason is not None]
        if blocked:
            # The import would refuse these rows itself, but never hears about them: they aren't sent.
            listed = "; ".join(f"{row.aha_reference or row.label}: {row.blocked_reason}" for row in blocked)
            warnings.append(f"not imported, because the app blocks {len(blocked)} of its rows: {listed}")
        self._refuse_launches_that_are_not_the_demos(importer, preview)
        imported = self._imports.launch_import(
            importer,
            LaunchImportRequest(
                blob_key=preview.blob_key,
                sheet=preview.sheet,
                groups=[GroupChoice(group.aha_value, group.default_target) for group in preview.groups],
                # Every launch a row touches has passed the check above, so a demo solution that sits in
                # another demo launch (or in none) goes where the export puts it.
                rows=[
                    RowChoice(row.index, confirm_move=True)
                    for row in preview.rows
                    if row.blocked_reason is None
                ],
            ),
        )

        # ---- what is in the launches now, by reference #
        references = [row.aha_reference for row in preview.rows if row.aha_reference]
        with self._uow_factory() as uow:
            in_launches = [s for s in uow.solutions.find_by_aha([], references) if s.launch_id is not None]
            launch_names = {launch.id: launch.name for launch in uow.launches.list_all()}
        launch_ids = sorted({s.launch_id for s in in_launches if s.launch_id}, key=lambda i: launch_names[i])

        # ---- the team: the importer owns what the import created, so only they can add people
        added = 0
        for launch_id in launch_ids:
            present = {member.user_id for member in self._launches.get(importer, launch_id).members}
            for person in members:
                if person.id not in present:
                    try:
                        self._launches.add_member(importer, launch_id, person.id, MEMBER)
                    except NotPermittedError:
                        raise NotPermittedError(
                            f"{importer.display_name} can't add the team to {launch_names[launch_id]}: "
                            "only an owner of a launch can, and someone else made it"
                        ) from None
                    added += 1

        # ---- tiers: by the catalog's rank, set by the first person who may set one
        tiered = self._set_tiers(story, setter, in_launches, warnings)

        queued = 0
        if draft:
            for solution_id in tiered.solution_ids:
                # The same request answers with the jobs it made before, so count only the ones that are new.
                known = {job.id for job in self._jobs.latest_jobs(solution_id)}
                jobs = self._jobs.enqueue_generation(importer, solution_id, None)
                queued += sum(1 for job in jobs if job.id not in known)

        return DemoSeeded(
            launches=tuple(launch_names[i] for i in launch_ids),
            launches_created=len(imported.launches_created),
            solutions_imported=len(in_launches),
            rows_skipped=len(imported.skipped),
            members_added=added,
            tiers_set=tiered.set_now,
            jobs_queued=queued,
            warnings=tuple(warnings),
        )

    # ------------------------------------------------------------------ pieces
    def _refuse_launches_that_are_not_the_demos(self, importer: Actor, preview: LaunchPreview) -> None:
        """Stop before anything is written when the import would touch a launch that isn't the demo's own.

        A launch is the demo's own when the importer may manage it (so the team can be added) and it holds
        only solutions that are in this export. Two kinds of launch are looked at: the existing launches the
        groups go to (a demo name that is also a real launch's name matches it) and the launches the export's
        solutions sit in now (a demo solution that was moved into a real launch would be moved out again).
        Without this the import commits and the team step then fails half way, or demo rows land in a real
        launch."""
        targets = {
            group.default_target.launch_id
            for group in preview.groups
            if group.default_target.kind == "launch" and group.default_target.launch_id
        }
        sitting_in = {row.current_launch_id for row in preview.rows if row.current_launch_id}
        launch_ids = targets | sitting_in
        if not launch_ids:
            return
        in_export = {row.aha_solution_id for row in preview.rows if row.aha_solution_id}
        with self._uow_factory() as uow:
            names = {launch.id: launch.name for launch in uow.launches.list_all()}
            may_manage = {i: can_manage(importer, uow.launches.members(i)) for i in launch_ids}
            held = uow.solutions.list_for_launches(launch_ids)
        problems: list[str] = []
        for launch_id in sorted(launch_ids, key=lambda i: names.get(i, i)):
            others = sum(1 for s in held if s.launch_id == launch_id and s.aha_solution_id not in in_export)
            reasons: list[str] = []
            if not may_manage[launch_id]:
                reasons.append(f"{importer.display_name} is not an owner of it")
            if others:
                many = others != 1
                reasons.append(
                    f"it holds {others} solution{'s' if many else ''} that {'are' if many else 'is'} "
                    "not in this export"
                )
            if reasons:
                here = [
                    row.aha_reference or row.label
                    for row in preview.rows
                    if row.current_launch_id == launch_id
                ]
                inside = f"; in it from this export: {', '.join(here)}" if here else ""
                problems.append(f"{names.get(launch_id, launch_id)} ({' and '.join(reasons)}{inside})")
        if problems:
            raise InvalidInputError(
                "the demo seed only works in launches of its own, and it found: "
                + "; ".join(problems)
                + ". Nothing was imported. Give the demo launches names no real launch has, move the demo "
                "solutions out of that launch (an administrator can), or seed a database of its own."
            )

    def _actor(self, email: str) -> Actor:
        with self._uow_factory() as uow:
            user = uow.identity.get_user_by_email(email)
        if user is None or not user.is_active:
            raise NotFoundError(f"no active user has the email {email}: run `gtm seed dev-users` first")
        return user.to_actor()

    def _tier_setter(self, people: Sequence[Actor]) -> Actor:
        """The first person who may set a tier (the approver of the asset that decides it, so a catalog change
        moves it from one dev user to another). ``InvalidInputError`` when there is none."""
        catalog = self._catalog.current
        setter = next((person for person in people if can_set_tier(person, catalog)), None)
        if setter is None:
            raise InvalidInputError(NO_TIER_SETTER)
        return setter

    def _set_tiers(
        self,
        story: DemoStory,
        setter: Actor | None,
        in_launches: Sequence[Solution],
        warnings: list[str],
    ) -> _Tiered:
        by_rank = {tier.rank: tier.key for tier in self._catalog.current.tiers_by_rank()}
        by_reference = {s.aha_reference: s for s in in_launches if s.aha_reference}
        solution_ids: list[str] = []
        set_now = 0
        for reference, rank in story.tier_ranks.items():
            solution = by_reference.get(reference)
            if solution is None:
                warnings.append(
                    f"no solution with the reference # {reference} was imported: its tier is not set"
                )
                continue
            tier_key = by_rank.get(rank)
            if tier_key is None:
                warnings.append(f"the catalog has no tier of rank {rank}: the tier of {reference} is not set")
                continue
            if solution.tier_key != tier_key:
                if setter is None:  # the check at the start found one whenever the story has tiers
                    raise InvalidInputError(NO_TIER_SETTER)
                self._solutions.set_tier(setter, solution.id, tier_key)
                set_now += 1
            solution_ids.append(solution.id)
        return _Tiered(solution_ids, set_now)
