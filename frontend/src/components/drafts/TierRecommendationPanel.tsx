import { useId } from "react";
import { Sparkles } from "lucide-react";
import type { Solution, TierRecommendation } from "@/api/types";
import { ErrorAlert, PermissionNote } from "@/components/solutions/shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useTiers } from "@/hooks/useCatalog";
import { can, useMe } from "@/hooks/useMe";
import { useSetTier } from "@/hooks/useSolutions";
import { usableTier } from "@/lib/tiers";
import { errorMessage } from "@/lib/errors";

const NO_TIER_PERMISSION =
  "You can read this recommendation but not set the tier. Contact your administrator to get access.";

/**
 * The tier decider's recommendation and its reasoning, as the model wrote it. Nothing here applies it: a
 * person sets the tier with "Use [tier]", which is the same audited tier change as the Plan tab's.
 */
export function TierRecommendationPanel({
  solution,
  recommendation,
}: {
  solution: Solution;
  recommendation: TierRecommendation;
}) {
  const { data: me } = useMe();
  const { tiers, tierLabel } = useTiers();
  const setTier = useSetTier(solution.id);
  const canWrite = can(me, "context:write");
  const headingId = useId();
  const permissionId = useId();
  const usable = usableTier(recommendation.recommended_tier, solution.tier_key, tiers);

  return (
    <section aria-labelledby={headingId} className="space-y-3">
      <h4 id={headingId} className="font-medium">
        Tier recommendation
      </h4>
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant="secondary">
          <Sparkles aria-hidden />
          Recommended: {tierLabel(recommendation.recommended_tier)}
        </Badge>
        <span className="text-sm text-muted-foreground">
          Confidence: {recommendation.confidence}
        </span>
        {usable && (
          <Button
            size="sm"
            disabled={!canWrite || setTier.isPending}
            aria-describedby={canWrite ? undefined : permissionId}
            onClick={() => setTier.mutate(usable)}
          >
            {setTier.isPending ? "Setting tier..." : `Use ${tierLabel(usable)}`}
          </Button>
        )}
      </div>
      {usable && !canWrite && (
        <PermissionNote id={permissionId}>{NO_TIER_PERMISSION}</PermissionNote>
      )}
      {setTier.isError && <ErrorAlert>{errorMessage(setTier.error, "set tier")}</ErrorAlert>}
      {setTier.isSuccess && (
        <p role="status" className="text-sm">
          Tier set to {tierLabel(setTier.variables)}
        </p>
      )}
      <p className="text-sm">{recommendation.summary.text}</p>
      <p className="text-sm text-muted-foreground">{recommendation.confidence_reason.text}</p>

      {recommendation.criteria.length > 0 && (
        <Table aria-label="Tier criteria">
          <TableHeader>
            <TableRow>
              <TableHead>Criterion</TableHead>
              <TableHead>Level</TableHead>
              <TableHead>Fits</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {recommendation.criteria.map((criterion) => (
              <TableRow key={criterion.criterion}>
                <TableCell className="align-top font-medium">{criterion.criterion}</TableCell>
                <TableCell className="align-top whitespace-normal">{criterion.level}</TableCell>
                <TableCell className="align-top">{tierLabel(criterion.fits_tier)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
      {recommendation.neighbours.length > 0 && (
        <div className="space-y-1">
          <h5 className="text-sm font-medium">Why not another tier</h5>
          <ul className="list-disc space-y-1 pl-5 text-sm">
            {recommendation.neighbours.map((neighbour) => (
              <li key={neighbour.tier}>
                <span className="font-medium">{tierLabel(neighbour.tier)}</span>{" "}
                {neighbour.why_not.text}
              </li>
            ))}
          </ul>
        </div>
      )}
      {recommendation.conditions_suggested.length > 0 && (
        <div className="space-y-1">
          <h5 className="text-sm font-medium">Conditions to confirm</h5>
          <ul className="list-disc space-y-1 pl-5 text-sm">
            {recommendation.conditions_suggested.map((suggestion) => (
              <li key={suggestion.condition}>
                <span className="font-medium">{suggestion.condition}</span> {suggestion.reason.text}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
