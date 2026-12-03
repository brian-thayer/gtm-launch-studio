import { FileText, RefreshCw } from "lucide-react";
import { BrandIcon, EmptyState } from "@/components/brand";
import { ErrorAlert } from "@/components/solutions/shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useAssets } from "@/hooks/useGeneration";
import { errorMessage } from "@/lib/errors";
import { formatDateTime } from "@/lib/time";

/**
 * The assets that have a draft. Reading one (citations, checks, copy and download) is the draft viewer's job
 * (S38). Every draft is labelled as not reviewed: nothing here can change a draft's status.
 */
export function DraftsTab({
  solutionId,
  onOpenPlan,
}: {
  solutionId: string;
  onOpenPlan: () => void;
}) {
  const assets = useAssets(solutionId);

  return (
    <section aria-labelledby="drafts-heading" className="space-y-4">
      <h2 id="drafts-heading" className="text-xl">
        Drafts
      </h2>
      {assets.isPending && <p role="status">Loading drafts...</p>}
      {assets.isError && <ErrorAlert>{errorMessage(assets.error, "load drafts")}</ErrorAlert>}
      {assets.data?.length === 0 && (
        <EmptyState
          icon={<BrandIcon slot="drafts" fallback={FileText} />}
          title="No drafts yet"
          description="Generate drafts from the Plan tab. Each one appears here when it is ready."
          action={
            <Button variant="outline" onClick={onOpenPlan}>
              Open plan
            </Button>
          }
        />
      )}
      {assets.data && assets.data.length > 0 && (
        <ul className="divide-y rounded-md border">
          {assets.data.map((asset) => (
            <li key={asset.asset_key} className="flex flex-wrap items-center gap-3 p-3">
              <span className="font-medium">{asset.name}</span>
              <Badge variant="outline">Version {asset.latest.version}</Badge>
              <Badge variant="secondary">Draft, not reviewed</Badge>
              {asset.latest.context_changed && (
                <Badge variant="outline">
                  <RefreshCw aria-hidden />
                  Context changed since this draft
                </Badge>
              )}
              <span className="ml-auto text-sm text-muted-foreground">
                Last updated{" "}
                <time dateTime={asset.latest.created_at}>
                  {formatDateTime(asset.latest.created_at)}
                </time>
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
