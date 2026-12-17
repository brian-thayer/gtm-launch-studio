import { useId } from "react";
import type { Board } from "@/api/types";
import { ReadinessBar, SegmentedBar } from "@/components/launches/ReadinessBar";
import { StatusChip } from "@/components/launches/StatusChip";
import { Badge } from "@/components/ui/badge";
import { useMe } from "@/hooks/useMe";

/** The count of one status in a readiness, as the API gave it (0 when it lists none). */
const countOf = (counts: Board["summary"]["counts_by_status"], status: string) =>
  counts.find((part) => part.status === status)?.count ?? 0;

/**
 * The launch summary above the board (S46d): where the launch stands, and who needs to act. It is the API's
 * `summary`, `by_tier` and `by_role` as sent and nothing more: the UI adds up nothing, so a role's row can add
 * up to more than the launch's total (an asset two roles may approve is counted under each) and the page says
 * so. The list of statuses uses the grid's chips, so it is also the key to the icons. A native disclosure, open
 * by default. "Waiting for your review" turns on the board's review filter.
 */
export function BoardSummary({ board, onReviewMine }: { board: Board; onReviewMine: () => void }) {
  const { data: me } = useMe();
  const ids = useId();
  const mine = new Set((me?.role_info ?? []).map((role) => role.key));
  // One column per status the API lists, left out when it is zero in every row.
  const statuses = board.summary.counts_by_status.filter((part) =>
    board.by_role.some((row) => countOf(row.readiness.counts_by_status, part.status) > 0),
  );
  const waiting = board.summary.ready_for_my_review;

  return (
    <details open>
      <summary className="cursor-pointer py-1 text-sm font-medium focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-foreground">
        Launch summary
      </summary>
      <div className="mt-2 grid gap-4 md:grid-cols-2">
        <section aria-labelledby={`${ids}-stands`} className="space-y-3 rounded-lg border p-4">
          <h3 id={`${ids}-stands`} className="font-heading text-[15px] font-semibold">
            Where the launch stands
          </h3>
          <ReadinessBar readiness={board.summary} chips />
          {board.by_tier.length > 0 && (
            <table aria-label="Progress by tier" className="w-full text-[13px]">
              <thead>
                <tr className="text-left text-xs">
                  <th scope="col" className="py-1 pr-2 font-semibold">
                    Tier
                  </th>
                  <th scope="col" className="px-2 py-1 text-right font-semibold">
                    Solutions
                  </th>
                  <th scope="col" className="px-2 py-1 text-right font-semibold">
                    Done
                  </th>
                  <th scope="col" className="w-1/3 py-1 pl-2">
                    <span className="sr-only">Progress</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {board.by_tier.map((tier) => (
                  <tr key={tier.tier_key ?? "none"} className="border-t">
                    <th scope="row" className="py-1.5 pr-2 text-left font-normal">
                      {tier.tier_label}
                    </th>
                    <td className="px-2 py-1.5 text-right tabular-nums">{tier.solutions}</td>
                    <td className="px-2 py-1.5 text-right tabular-nums">
                      {tier.readiness.done}/{tier.readiness.plannable}
                    </td>
                    <td className="py-1.5 pl-2">
                      <SegmentedBar readiness={tier.readiness} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>

        <section aria-labelledby={`${ids}-act`} className="space-y-3 rounded-lg border p-4">
          <h3 id={`${ids}-act`} className="font-heading text-[15px] font-semibold">
            Who needs to act
          </h3>
          <p className="text-xs text-muted-foreground">
            Assets by the role that approves them. An asset two roles can approve counts under each,
            so the rows can add up to more than the launch&apos;s total.
          </p>
          {board.by_role.length > 0 ? (
            <table aria-label="Assets by approver role and status" className="w-full text-[13px]">
              <thead>
                <tr className="text-left text-xs">
                  <th scope="col" className="py-1 pr-2 font-semibold">
                    Role
                  </th>
                  {statuses.map((part) => (
                    <th
                      key={part.status}
                      scope="col"
                      title={part.label}
                      className="px-1 py-1 text-center align-bottom"
                    >
                      <span className="sr-only">{part.label}</span>
                      <StatusChip status={part.status} size="sm" />
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {board.by_role.map((row) => (
                  <tr key={row.role.key} className="border-t">
                    <th scope="row" className="py-1.5 pr-2 text-left font-normal">
                      {row.role.label}
                      {mine.has(row.role.key) && (
                        <Badge variant="secondary" className="ml-1.5">
                          You
                        </Badge>
                      )}
                    </th>
                    {statuses.map((part) => (
                      <td key={part.status} className="px-1 py-1.5 text-center tabular-nums">
                        {countOf(row.readiness.counts_by_status, part.status)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="text-sm text-muted-foreground">
              No asset on this board has an approver yet.
            </p>
          )}
          {waiting > 0 && (
            <button
              type="button"
              onClick={onReviewMine}
              className="text-sm font-medium text-primary underline underline-offset-4 focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-foreground"
            >
              Waiting for your review: {waiting}
            </button>
          )}
        </section>
      </div>
    </details>
  );
}
