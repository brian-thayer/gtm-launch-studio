import { Link } from "@tanstack/react-router";
import type { BoardCell, BoardColumn } from "@/api/types";
import { StatusChip } from "@/components/launches/StatusChip";
import type { CardTarget } from "@/hooks/useCellCard";
import { cellChip, NOT_IN_PLAN } from "@/lib/board";
import { cellName } from "@/lib/cellName";
import { isStaleCell, SEVERITY_DOTS } from "@/lib/freshness";
import { cn } from "@/lib/utils";

/** What a cell tells the board's one hover and focus card (`useCellCard`). */
export interface CardControls {
  show: (target: CardTarget) => void;
  hide: () => void;
  hideSoon: () => void;
}

/** One to three dots beside a stale draft's icon: minor, moderate, major. Decoration: the words say it too. */
function SeverityDots({ count }: { count: number }) {
  return (
    <span aria-hidden className="flex h-[5px] gap-0.5">
      {Array.from({ length: count }, (_, index) => (
        <i key={index} className="size-[5px] rounded-full bg-foreground" />
      ))}
    </span>
  );
}

/**
 * One grid position: a 40 by 44 px link with the status as an icon on a tinted chip and, for a stale draft, its
 * severity as dots. Everything the icon stands for is in the link's accessible name (`cellName`) and in the
 * card that opens on hover or focus. A solution whose plan lacks the asset has no cell: a dash, with "Not in
 * this solution's plan" for a screen reader. The link opens the draft, or the plan where there is no draft, so
 * the asset is drafted or retried there. `highlight` marks a cell the filters match; `can_review` outlines the
 * chip of a draft the signed-in person can decide on.
 */
export function BoardCellButton({
  cell,
  column,
  highlight,
  card,
}: {
  cell: BoardCell | undefined;
  column: BoardColumn;
  highlight: boolean;
  card: CardControls;
}) {
  if (!cell) {
    return (
      <td className="h-[54px] border-b text-center text-muted-foreground">
        <span aria-hidden>&ndash;</span>
        <span className="sr-only">{NOT_IN_PLAN}</span>
      </td>
    );
  }
  const { icon, chipClass, spin } = cellChip(cell);
  const dots = isStaleCell(cell) && cell.severity ? SEVERITY_DOTS[cell.severity] : 0;
  const open = (element: HTMLElement) => card.show({ anchor: element, cell, column });
  return (
    <td
      className={cn(
        "h-[54px] border-b p-0 text-center align-middle",
        highlight && "bg-primary/10 ring-2 ring-primary/50 ring-inset",
      )}
    >
      <Link
        to="/solutions/$solutionId"
        params={{ solutionId: cell.solution_id }}
        // A draft opens in the Drafts tab. A cell with none has nothing to open there, so it opens the plan,
        // where the asset is drafted or retried.
        search={cell.version_id ? { tab: "drafts", asset: column.asset_key } : { tab: "plan" }}
        aria-label={cellName(cell, column)}
        onPointerEnter={(event) => open(event.currentTarget)}
        onPointerLeave={card.hideSoon}
        onFocus={(event) => open(event.currentTarget)}
        onBlur={card.hide}
        className="mx-auto flex h-11 w-10 flex-col items-center justify-center gap-[3px] rounded-lg focus-visible:outline-3 focus-visible:outline-offset-1 focus-visible:outline-foreground"
      >
        <StatusChip
          status={cell.status}
          icon={icon}
          chipClass={chipClass}
          spin={spin}
          className={cn(cell.can_review && "outline-2 outline-offset-1 outline-primary")}
        />
        {dots > 0 && <SeverityDots count={dots} />}
      </Link>
    </td>
  );
}

export { SeverityDots };
