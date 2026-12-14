import { getRouteApi, Link } from "@tanstack/react-router";
import { Layers, SearchX } from "lucide-react";
import { isApiError } from "@/api/client";
import { BrandIcon, EmptyState, PageHeader } from "@/components/brand";
import { ForbiddenPage } from "@/components/ForbiddenPage";
import { ContextTab } from "@/components/solutions/ContextTab";
import { DraftsTab } from "@/components/solutions/DraftsTab";
import { PlanTab } from "@/components/solutions/PlanTab";
import { ErrorAlert } from "@/components/solutions/shared";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useTiers } from "@/hooks/useCatalog";
import { useJobs } from "@/hooks/useGeneration";
import { useSolution } from "@/hooks/useSolutions";
import { errorMessage } from "@/lib/errors";
import type { SolutionTab } from "@/lib/navigation";

const solutionRoute = getRouteApi("/authenticated/solutions/$solutionId");

/**
 * One solution: its context, the plan its tier asks for and the drafts. The open tab is kept in the URL
 * (`?tab=`, and `?asset=` for the open draft), so a link or a reload opens the same tab. Jobs are read
 * here, not in the Plan tab, so they keep polling and the Drafts tab refreshes when one finishes,
 * whichever tab is open.
 */
export function SolutionPage() {
  const { solutionId } = solutionRoute.useParams();
  const { tab = "context", asset } = solutionRoute.useSearch();
  const navigate = solutionRoute.useNavigate();
  const onTabChange = (next: SolutionTab) =>
    void navigate({ search: { tab: next }, replace: true });
  const onAssetChange = (assetKey: string) =>
    void navigate({ search: { tab: "drafts", asset: assetKey }, replace: true });
  const solution = useSolution(solutionId);
  const jobs = useJobs(solutionId);
  const { tierLabel } = useTiers();

  if (isApiError(solution.error) && solution.error.status === 403) {
    return <ForbiddenPage what="this solution" />;
  }
  if (isApiError(solution.error) && solution.error.status === 404) {
    return (
      <EmptyState
        icon={<BrandIcon slot="empty" fallback={SearchX} />}
        title="Solution not found"
        description="It may have been removed, or the link is not right."
        action={
          <Link
            to="/solutions"
            className="text-sm font-medium text-primary underline underline-offset-4"
          >
            Open solutions
          </Link>
        }
      />
    );
  }

  return (
    <section className="space-y-6">
      <PageHeader
        eyebrow="Solution"
        title={solution.data?.name ?? "Solution"}
        description={solution.data?.description ?? undefined}
        icon={<BrandIcon slot="solutions" fallback={Layers} />}
        actions={
          solution.data && (
            <Badge variant="secondary">
              {solution.data.tier_key
                ? `Tier: ${tierLabel(solution.data.tier_key)}`
                : "No tier set"}
            </Badge>
          )
        }
      />
      {solution.isPending && <p role="status">Loading solution...</p>}
      {solution.isError && <ErrorAlert>{errorMessage(solution.error, "load solution")}</ErrorAlert>}

      {solution.data && (
        <Tabs value={tab} onValueChange={(next) => onTabChange(next as SolutionTab)}>
          <TabsList>
            <TabsTrigger value="context">Context</TabsTrigger>
            <TabsTrigger value="plan">Plan</TabsTrigger>
            <TabsTrigger value="drafts">Drafts</TabsTrigger>
          </TabsList>
          <TabsContent value="context" className="pt-4">
            <ContextTab solutionId={solutionId} />
          </TabsContent>
          <TabsContent value="plan" className="pt-4">
            <PlanTab solution={solution.data} jobs={jobs.data} />
          </TabsContent>
          <TabsContent value="drafts" className="pt-4">
            <DraftsTab
              solution={solution.data}
              jobs={jobs.data}
              asset={asset}
              onAssetChange={onAssetChange}
              onOpenPlan={() => onTabChange("plan")}
            />
          </TabsContent>
        </Tabs>
      )}
    </section>
  );
}
