import type { Readiness } from "@/api/types";
import { StatusChip } from "@/components/launches/StatusChip";
import { StatusLabel } from "@/components/StatusLabel";
import { CELL_STATUS, drawnParts } from "@/lib/board";
import { cn } from "@/lib/utils";

/**
 * A thin segmented bar: a segment per status, its width the count as a flex ratio (so nothing is computed
 * here), a status with no cells draws nothing. Decoration for people who see colour (`aria-hidden`): the
 * numbers are text beside it.
 */
export function SegmentedBar({
  readiness,
  className,
}: {
  readiness: Readiness;
  className?: string;
}) {
  return (
    <div
      aria-hidden
      className={cn("flex h-2 w-full gap-0.5 overflow-hidden rounded-full bg-muted", className)}
    >
      {drawnParts(readiness).map((part) => (
        <span
          key={part.status}
          data-status={part.status}
          className={cn("h-full rounded-full", CELL_STATUS[part.status].barClass)}
          style={{ flex: `${part.count} 1 0` }}
        />
      ))}
    </div>
  );
}

/**
 * How far a launch's assets have come, as the API counted them: a headline, a thin segmented bar and a legend
 * with a count for each status. The bar is decoration for people who see colour (`aria-hidden`); the headline
 * and the legend carry every number as text, with an icon, so no status is told by colour alone. Segment
 * widths are the counts as they came (a flex ratio), a status with no cells draws nothing, and "not available"
 * is left out because the API does not count it in `plannable`. `chips` draws each status's icon on the chip
 * the launch board uses, so the list is also the key to the board's cells (the launch summary); Home's cards
 * use the plain icons.
 */
export function ReadinessBar({
  readiness,
  chips = false,
  className,
}: {
  readiness: Readiness;
  chips?: boolean;
  className?: string;
}) {
  const parts = drawnParts(readiness);
  return (
    <div className={cn("space-y-2", className)}>
      <p className="text-sm font-medium">
        {readiness.plannable === 0
          ? "No assets planned yet"
          : `${readiness.done}/${readiness.plannable} assets done`}
      </p>
      <SegmentedBar readiness={readiness} />
      {parts.length > 0 && (
        <ul
          aria-label="Assets by status"
          className={cn("flex flex-wrap text-xs", chips ? "gap-x-4 gap-y-1.5" : "gap-x-4 gap-y-1")}
        >
          {parts.map((part) => {
            const { icon, iconClass } = CELL_STATUS[part.status];
            return (
              <li key={part.status}>
                {chips ? (
                  <span className="inline-flex items-center gap-1.5">
                    <StatusChip status={part.status} size="sm" />
                    {`${part.label}: ${part.count}`}
                  </span>
                ) : (
                  <StatusLabel
                    label={`${part.label}: ${part.count}`}
                    icon={icon}
                    className={iconClass}
                  />
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
