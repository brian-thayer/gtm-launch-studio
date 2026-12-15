"""Read what Aha! imports changed (S17c, ADR-0010): a launch's import history, one import's change report,
and the latest import behind each solution.

Imports are written by ``AhaImportService``, in the transaction that changes the facts. This service only
reads, so it writes no audit event. Launches are open to every signed-in person (ADR-0011), so the only 404
is for a launch or an import that doesn't exist.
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

        ``NotFoundError`` for an unknown launch."""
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
        left shows no facts. With none: every solution the import handled, whichever launch they are in.

        ``NotFoundError`` for an unknown import, an unknown launch and an import that didn't touch the
        launch."""
        with self._uow_factory() as uow:
            if launch_id is not None:
                LaunchAccess.require_launch(uow, actor, launch_id)
            if uow.aha_imports.get(import_id) is None:
                raise NotFoundError(NO_IMPORT)
            rows = uow.aha_imports.solution_rows(import_id, launch_id)
            if launch_id is not None and not rows:
                raise NotFoundError(NO_IMPORT)
            solutions = uow.solutions.get_many([row.solution_id for row in rows])
            shown = [row for row in rows if row.solution_id in solutions]
            readable = [row.solution_id for row in shown if outcome_in(row, launch_id) != "moved_out"]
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
