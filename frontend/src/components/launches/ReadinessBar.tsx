import type { Readiness } from "@/api/types";
import { StatusLabel } from "@/components/StatusLabel";
import { CELL_STATUS } from "@/lib/board";
import { cn } from "@/lib/utils";

/**
 * How far a launch's assets have come, as the API counted them: a headline, a thin segmented bar and a legend
 * with a count for each status. The bar is decoration for people who see colour (`aria-hidden`); the headline
 * and the legend carry every number as text, with an icon, so no status is told by colour alone. Segment
 * widths are the counts as they came (a flex ratio), a status with no cells draws nothing, and "not available"
 * is left out because the API does not count it in `plannable`.
 */
export function ReadinessBar({
  readiness,
  className,
}: {
  readiness: Readiness;
  className?: string;
}) {
  const parts = readiness.counts_by_status.filter(
    (part) => part.status !== "not_available" && part.count > 0,
  );
  return (
    <div className={cn("space-y-2", className)}>
      <p className="text-sm font-medium">
        {readiness.plannable === 0
          ? "No assets planned yet"
          : `${readiness.done}/${readiness.plannable} assets done`}
      </p>
      <div aria-hidden className="flex h-2 w-full gap-0.5 overflow-hidden rounded-full bg-muted">
        {parts.map((part) => (
          <span
            key={part.status}
            data-status={part.status}
            className={cn("h-full rounded-full", CELL_STATUS[part.status].barClass)}
            style={{ flex: `${part.count} 1 0` }}
          />
        ))}
      </div>
      {parts.length > 0 && (
        <ul aria-label="Assets by status" className="flex flex-wrap gap-x-4 gap-y-1 text-xs">
          {parts.map((part) => {
            const { icon, iconClass } = CELL_STATUS[part.status];
            return (
              <li key={part.status}>
                <StatusLabel
                  label={`${part.label}: ${part.count}`}
                  icon={icon}
                  className={iconClass}
                />
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
