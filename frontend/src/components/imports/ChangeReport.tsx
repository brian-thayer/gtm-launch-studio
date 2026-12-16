import type { FactChange, SolutionChanges } from "@/api/types";
import { FactChangeList } from "@/components/imports/FactChangeList";
import { ImpactList } from "@/components/imports/ImpactList";
import { ErrorAlert } from "@/components/solutions/shared";
import { useImportImpact } from "@/hooks/useFreshness";
import { useImportChanges } from "@/hooks/useImports";
import { errorMessage } from "@/lib/errors";
import { plural } from "@/lib/text";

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
 *
 * With `impact` (the Imports tab) each solution also lists the drafts this import made stale, with their
 * severity, next to the facts that did it (S37, `GET .../impact`). A failure to read the impact is shown once
 * and leaves the fact changes as they are.
 */
export function ChangeReport({
  launchId,
  importId,
  impact = false,
}: {
  launchId: string;
  importId: string;
  impact?: boolean;
}) {
  const changes = useImportChanges(launchId, importId);
  const stale = useImportImpact(launchId, impact ? importId : null);
  if (changes.isPending) return <p role="status">Loading changes...</p>;
  if (changes.isError)
    return <ErrorAlert>{errorMessage(changes.error, "load changes")}</ErrorAlert>;
  if (changes.data.length === 0) {
    return <p className="text-sm text-muted-foreground">No solutions in this launch changed</p>;
  }
  const assetsOf = (solutionId: string) =>
    stale.data?.find((entry) => entry.solution_id === solutionId)?.assets;
  return (
    <div className="space-y-2">
      {impact && stale.isError && (
        <ErrorAlert>{errorMessage(stale.error, "load which drafts need an update")}</ErrorAlert>
      )}
      <ul aria-label="Solutions in this import" className="space-y-2">
        {changes.data.map((solution) => {
          const assets = assetsOf(solution.solution_id);
          return (
            <li key={solution.solution_id} className="rounded-md border p-3">
              <details>
                <summary className="cursor-pointer text-sm">
                  <span className="font-medium">{solution.solution_name}</span>
                  {` · Aha! reference ${solution.aha_reference ?? "(None)"} · ${OUTCOME[solution.outcome]} · `}
                  {`${countOf(solution.facts, "added")} added, ${countOf(solution.facts, "changed")} changed, ${countOf(solution.facts, "retired")} retired`}
                  {assets && assets.length > 0 && ` · ${plural(assets.length, "draft")} to update`}
                </summary>
                <div className="space-y-3 pt-3">
                  <FactChangeList changes={solution.facts} />
                  {impact && solution.outcome !== "created" && (
                    <div className="space-y-2">
                      <p className="text-sm font-medium">Impact on drafts</p>
                      {stale.isPending ? (
                        <p role="status" className="text-sm text-muted-foreground">
                          Loading impact...
                        </p>
                      ) : (
                        !stale.isError && (
                          <ImpactList
                            solutionId={solution.solution_id}
                            assets={assets ?? []}
                            facts={solution.facts}
                          />
                        )
                      )}
                    </div>
                  )}
                </div>
              </details>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
