import { FileText, RefreshCw } from "lucide-react";
import type { Job, Solution } from "@/api/types";
import { BrandIcon, EmptyState } from "@/components/brand";
import { DraftViewer } from "@/components/drafts/DraftViewer";
import { PackPanel } from "@/components/drafts/PackPanel";
import { ErrorAlert } from "@/components/solutions/shared";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useAssets } from "@/hooks/useGeneration";
import { errorMessage } from "@/lib/errors";
import { freshnessBadge } from "@/lib/freshness";

/**
 * The assets that have a draft, one inner tab each, showing its latest version in the draft viewer, and the
 * asset pack download above them. Every draft is labelled as not approved: nothing here can change a draft's
 * status. `jobs` come from the page.
 */
export function DraftsTab({
  solution,
  jobs,
  asset,
  onAssetChange,
  onOpenPlan,
}: {
  solution: Solution;
  jobs: Job[] | undefined;
  /** The asset key the page's URL names (`?asset=`), for a link from the launch board. */
  asset: string | undefined;
  onAssetChange: (assetKey: string) => void;
  onOpenPlan: () => void;
}) {
  const assets = useAssets(solution.id);
  const list = assets.data ?? [];
  // The pick lives in the URL; one that isn't listed (no draft of it yet) falls back to the first draft.
  const selected = list.some((item) => item.asset_key === asset) ? asset : list[0]?.asset_key;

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
      {list.length > 0 && <PackPanel solutionId={solution.id} />}
      {selected && (
        <Tabs
          orientation="vertical"
          value={selected}
          onValueChange={onAssetChange}
          className="items-start gap-6"
        >
          <TabsList variant="line" aria-label="Drafts" className="w-56 shrink-0">
            {list.map((asset) => (
              <TabsTrigger key={asset.asset_key} value={asset.asset_key} className="py-2">
                <span className="truncate">{asset.name}</span>
                {asset.latest.freshness.stale && (
                  <>
                    <RefreshCw aria-hidden />{" "}
                    <span className="sr-only">({freshnessBadge(asset.latest.freshness)})</span>
                  </>
                )}
              </TabsTrigger>
            ))}
          </TabsList>
          {list.map((asset) => (
            <TabsContent key={asset.asset_key} value={asset.asset_key} className="min-w-0">
              <DraftViewer
                solution={solution}
                assetKey={asset.asset_key}
                job={jobs?.find((job) => job.asset_key === asset.asset_key)}
              />
            </TabsContent>
          ))}
        </Tabs>
      )}
    </section>
  );
}
