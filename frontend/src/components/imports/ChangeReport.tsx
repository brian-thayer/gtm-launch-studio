import type { FactChange, SolutionChanges } from "@/api/types";
import { FactChangeList } from "@/components/imports/FactChangeList";
import { ErrorAlert } from "@/components/solutions/shared";
import { useImportChanges } from "@/hooks/useImports";
import { errorMessage } from "@/lib/errors";

const OUTCOME: Record<SolutionChanges["outcome"], string> = {
  created: "Created",
  updated: "Updated",
  unchanged: "No changes",
  moved_in: "Moved in",
  moved_out: "Moved out",
};

const countOf = (facts: FactChange[], kind: FactChange["kind"]) =>
  facts.filter((fact) => fact.kind === kind).length;

/**
 * What one import did to each solution of one launch, as the API reports it: the outcome, and each solution
 * opens to its fact changes. Shared by the wizard's last step and the launch's Imports tab. A caller with no
 * import to read (an import that wrote nothing has no record) renders no report.
 */
export function ChangeReport({ launchId, importId }: { launchId: string; importId: string }) {
  const changes = useImportChanges(launchId, importId);
  if (changes.isPending) return <p role="status">Loading changes...</p>;
  if (changes.isError)
    return <ErrorAlert>{errorMessage(changes.error, "load changes")}</ErrorAlert>;
  if (changes.data.length === 0) {
    return <p className="text-sm text-muted-foreground">No solutions in this launch changed</p>;
  }
  return (
    <ul aria-label="Solutions in this import" className="space-y-2">
      {changes.data.map((solution) => (
        <li key={solution.solution_id} className="rounded-md border p-3">
          <details>
            <summary className="cursor-pointer text-sm">
              <span className="font-medium">{solution.solution_name}</span>
              {` · Aha! reference ${solution.aha_reference ?? "(None)"} · ${OUTCOME[solution.outcome]} · `}
              {`${countOf(solution.facts, "added")} added, ${countOf(solution.facts, "changed")} changed, ${countOf(solution.facts, "retired")} retired`}
            </summary>
            <div className="pt-3">
              <FactChangeList changes={solution.facts} />
            </div>
          </details>
        </li>
      ))}
    </ul>
  );
}
