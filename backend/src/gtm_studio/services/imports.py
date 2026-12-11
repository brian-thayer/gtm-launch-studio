"""Read what Aha! imports changed (S17c, ADR-0010): a launch's import history, one import's change report,
and the latest import behind each solution.

Imports are written by ``AhaImportService``, in the transaction that changes the facts. This service only
reads, so it writes no audit event. Access follows the launch: a non-member gets the same 404 as for a launch
that doesn't exist, and a solution's fact values are shown only to someone who can see the solution now.
"""

from collections.abc import Collection

from gtm_studio.domain.changes import (
    ImportListItem,
    LastImport,
    SolutionChanges,
    changes_by_solution,
    outcome_in,
    summarize,
)
from gtm_studio.domain.errors import NotFoundError
from gtm_studio.domain.identity import Actor
from gtm_studio.services.launches import LaunchAccess
from gtm_studio.services.ports import UnitOfWorkFactory

NO_IMPORT = "no such import"


class ImportService:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def list_for_launch(self, actor: Actor, launch_id: str) -> list[ImportListItem]:
        """The imports that put a solution in the launch, kept one there or took one out of it, newest first.
        Each summary counts only the launch's own solutions, never the other launches the file touched.

        ``NotFoundError`` for an unknown launch and for one ``actor`` isn't in."""
        with self._uow_factory() as uow:
            LaunchAccess.require_launch(uow, actor, launch_id)
            entries = uow.aha_imports.for_launch(launch_id)
        return [
            ImportListItem(
                id=entry.record.id,
                at=entry.record.at,
                imported_by_user_id=entry.record.imported_by_user_id,
                imported_by_name=entry.imported_by_name,
                filename=entry.filename,
                sheet=entry.record.sheet,
                summary=summarize(row for row in entry.rows if row.launch_id == launch_id),
            )
            for entry in entries
        ]

    def changes(self, actor: Actor, import_id: str, launch_id: str | None = None) -> list[SolutionChanges]:
        """What the import did to each solution: created, updated, unchanged, or moved in or out of the
        launch, with the facts it added, changed (old value to new) and retired. By solution name.

        With ``launch_id``: the solutions that import put in the launch or took out of it. A solution that
        left shows no facts, and neither does one that has since moved to a launch ``actor`` isn't in. With
        none: the solutions ``actor`` can see now, whichever launch they are in.

        ``NotFoundError`` for an unknown import, an import that didn't touch the launch, and a launch
        ``actor`` isn't in: the answer doesn't tell them apart."""
        with self._uow_factory() as uow:
            if launch_id is not None:
                LaunchAccess.require_launch(uow, actor, launch_id)
            if uow.aha_imports.get(import_id) is None:
                raise NotFoundError(NO_IMPORT)
            rows = uow.aha_imports.solution_rows(import_id, launch_id)
            if launch_id is not None and not rows:
                raise NotFoundError(NO_IMPORT)
            solutions = uow.solutions.get_many([row.solution_id for row in rows])
            can_see = {s.id for s in LaunchAccess.visible(uow, actor, solutions.values())}
            shown = [
                row
                for row in rows
                if row.solution_id in solutions and (launch_id is not None or row.solution_id in can_see)
            ]
            readable = [
                row.solution_id
                for row in shown
                if row.solution_id in can_see and outcome_in(row, launch_id) != "moved_out"
            ]
            found = changes_by_solution(uow.aha_imports.fact_steps(import_id, readable))
            report = [
                SolutionChanges(
                    solution_id=row.solution_id,
                    solution_name=solutions[row.solution_id].name,
                    aha_reference=solutions[row.solution_id].aha_reference,
                    outcome=outcome_in(row, launch_id),
                    facts=tuple(found.get(row.solution_id, ())) if row.solution_id in readable else (),
                )
                for row in shown
            ]
        return sorted(report, key=lambda r: (r.solution_name.casefold(), r.solution_id))

    def last_import_for(self, solution_ids: Collection[str]) -> dict[str, LastImport]:
        """The newest import that handled each solution (a solution no import handled is absent), for the
        solution lists. A batch read with no access check: the caller passes solutions it was allowed to
        read."""
        with self._uow_factory() as uow:
            return uow.aha_imports.last_for(solution_ids)
