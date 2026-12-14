import { Link } from "@tanstack/react-router";
import type { LaunchImportResult, LaunchPreviewRow } from "@/api/types";
import { ChangeReport } from "@/components/imports/ChangeReport";
import { useLaunches } from "@/hooks/useLaunches";
import type { GroupChoice } from "@/lib/imports";

/**
 * The launch each handled row landed in, by row index. A created or moved solution carries its launch in the
 * API's answer (so a new launch is never matched by its name); an updated one stays where it was, in the launch
 * its group was matched to.
 */
function landedIn(
  result: LaunchImportResult,
  rows: LaunchPreviewRow[],
  choices: Record<string, GroupChoice>,
): Map<number, string> {
  const where = new Map<number, string>();
  for (const solution of result.solutions_created) where.set(solution.index, solution.launch_id);
  for (const solution of result.solutions_moved) where.set(solution.index, solution.to_launch_id);
  for (const solution of result.solutions_updated) {
    const target = choices[rows.find((row) => row.index === solution.index)?.group ?? ""]?.target;
    if (target?.kind === "launch") where.set(solution.index, target.launchId);
  }
  return where;
}

/**
 * Step 5: what the import did, as the API answered, and then each launch's change report (the same one the
 * launch's Imports tab opens). An import that changed nothing has no record to read, and says so.
 */
export function ResultStep({
  result,
  rows,
  choices,
  onClose,
}: {
  result: LaunchImportResult;
  rows: LaunchPreviewRow[];
  choices: Record<string, GroupChoice>;
  onClose: () => void;
}) {
  const launches = useLaunches();
  const importId = result.import_id ?? null;
  const byIndex = new Map(rows.map((row) => [row.index, row]));
  const label = (index: number) => byIndex.get(index)?.label ?? `Row ${index + 1}`;

  const updated = result.solutions_updated.filter((solution) => !solution.unchanged).length;
  const totals: Array<[string, number]> = [
    ["Launches created", result.launches_created.length],
    ["Solutions created", result.solutions_created.length],
    ["Solutions updated", updated],
    ["Solutions with no changes", result.solutions_updated.length - updated],
    ["Solutions moved", result.solutions_moved.length],
    ["Tiers set", result.tiers_set.length],
    ["Rows skipped", result.skipped.length],
  ];

  // The launches that received a row, in the order the file used them (a launch with none would be a 404).
  const where = landedIn(result, rows, choices);
  const landed = [
    ...new Set(
      rows.flatMap((row) => {
        const id = where.get(row.index);
        return id ? [id] : [];
      }),
    ),
  ];
  const nameOf = (id: string) =>
    launches.data?.find((launch) => launch.id === id)?.name ??
    result.launches_created.find((launch) => launch.launch_id === id)?.name ??
    "Launch";

  return (
    <div className="space-y-4">
      <div role="status">
        <ul aria-label="Import totals" className="grid gap-1 text-sm sm:grid-cols-2">
          {totals.map(([name, count]) => (
            <li key={name}>
              {name}: {count}
            </li>
          ))}
        </ul>
      </div>
      {result.launches_created.length > 0 && (
        <p className="text-sm">
          Created {result.launches_created.map((launch) => launch.name).join(", ")}. You are the
          owner.
        </p>
      )}
      {result.skipped.length > 0 && (
        <div className="space-y-1">
          <h3 className="text-sm font-medium">Skipped rows</h3>
          <ul aria-label="Skipped rows" className="list-disc space-y-1 pl-5 text-sm">
            {result.skipped.map((skipped) => (
              <li key={skipped.index}>
                {label(skipped.index)}: {skipped.reason}
              </li>
            ))}
          </ul>
        </div>
      )}
      {importId === null ? (
        // No record is written for an import that changed nothing. That is also the answer when the server
        // skipped every row, so the reason for "nothing changed" is only claimed when no row was skipped.
        <p className="text-sm">
          Nothing changed.
          {result.skipped.length === 0 && " Every imported row already had these values."}
        </p>
      ) : (
        landed.map((launchId) => (
          <section
            key={launchId}
            aria-label={`Changes in ${nameOf(launchId)}`}
            className="space-y-2"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-base font-medium">{nameOf(launchId)}</h3>
              <Link
                to="/launches/$launchId"
                params={{ launchId }}
                search={{ tab: "imports" }}
                onClick={onClose}
                className="text-sm font-medium text-primary underline underline-offset-4"
              >
                Open {nameOf(launchId)}
              </Link>
            </div>
            <ChangeReport launchId={launchId} importId={importId} />
          </section>
        ))
      )}
    </div>
  );
}
