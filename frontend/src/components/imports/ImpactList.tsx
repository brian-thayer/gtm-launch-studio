import { Link } from "@tanstack/react-router";
import type { FactChange, ImpactAsset } from "@/api/types";
import { Badge } from "@/components/ui/badge";
import { useAssetNames } from "@/hooks/useCatalog";
import { SEVERITY_LABEL } from "@/lib/freshness";
import { REVIEW_STATE } from "@/lib/review";

/**
 * The drafts one import made stale in one solution, as the API reported them (`GET .../impact`): each asset's
 * name as a link to its draft, the severity now (the API's word), where its review stands, whether a person
 * chose to wait, and the facts this import changed that touch it, named by the label the change report uses.
 * Nothing is counted or ranked here, and nothing starts a draft: the board's "Update drafts" and the draft's own
 * buttons do that, one request at a time.
 */
export function ImpactList({
  solutionId,
  assets,
  facts,
}: {
  solutionId: string;
  assets: ImpactAsset[];
  /** The solution's fact changes in the same report, for the label of each keypath. */
  facts: FactChange[];
}) {
  const nameOf = useAssetNames();
  const labelOf = (keypath: string) =>
    facts.find((fact) => fact.keypath === keypath)?.label ?? keypath;

  if (assets.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        No draft needs an update because of this import.
      </p>
    );
  }
  return (
    <ul aria-label="Drafts that need an update" className="space-y-2">
      {assets.map((asset) => {
        const { label, icon: Icon } = REVIEW_STATE[asset.review_state];
        return (
          <li key={asset.asset_key} className="space-y-1 rounded-md border p-2">
            <p className="flex flex-wrap items-center gap-2 text-sm">
              <Link
                to="/solutions/$solutionId"
                params={{ solutionId }}
                search={{ tab: "drafts", asset: asset.asset_key }}
                className="font-medium text-primary underline underline-offset-4"
              >
                {nameOf(asset.asset_key)}
              </Link>
              <Badge variant="outline">{SEVERITY_LABEL[asset.severity]}</Badge>
              <Badge variant="secondary">
                <Icon aria-hidden />
                {label}
              </Badge>
              {asset.deferred && <Badge variant="outline">Deferred</Badge>}
            </p>
            <p className="text-xs text-muted-foreground">
              Facts this import changed: {asset.changed_facts.map(labelOf).join(", ")}
            </p>
          </li>
        );
      })}
    </ul>
  );
}
