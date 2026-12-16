import {
  Ban,
  CircleDashed,
  CircleDot,
  CirclePause,
  Loader2,
  MessageSquareMore,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  XCircle,
  type LucideIcon,
} from "lucide-react";
import type { BoardCell, BoardColumn, CellStatus, Severity } from "@/api/types";
import { isStaleCell, isStaleStatus, staleDetail } from "@/lib/freshness";
import { relativeTime } from "@/lib/time";

/**
 * How each cell status looks: an icon (the text is the API's `label`) and the theme token of its bar segment.
 * Presentation only: what a status means, and how many cells have it, is the API's. `Record<CellStatus, ...>`
 * makes the compiler list every place that needs a line when the API adds a status.
 */
export const CELL_STATUS: Record<
  CellStatus,
  { icon: LucideIcon; iconClass?: string; barClass: string }
> = {
  not_available: { icon: Ban, barClass: "bg-border" },
  to_draft: { icon: CircleDashed, barClass: "bg-muted-foreground/70" },
  drafting: {
    icon: Loader2,
    iconClass: "animate-spin motion-reduce:animate-none",
    barClass: "bg-primary",
  },
  draft_failed: { icon: XCircle, iconClass: "text-destructive", barClass: "bg-destructive" },
  ready_for_review: { icon: CircleDot, barClass: "bg-primary/60" },
  changes_requested: { icon: MessageSquareMore, iconClass: "text-warning", barClass: "bg-warning" },
  approved: { icon: ShieldCheck, barClass: "bg-success" },
  // S37: the facts a draft was written from changed. Not done, so these never share the success colour.
  needs_update: { icon: RefreshCw, iconClass: "text-warning", barClass: "bg-warning/70" },
  approved_needs_update: { icon: ShieldAlert, iconClass: "text-warning", barClass: "bg-warning" },
};

/**
 * The icon of one cell: its status's, except that a stale draft a person chose to wait on shows a pause, so
 * work to do and work that waits never look alike (the words say it too, "Deferred").
 */
export function cellIcon(cell: BoardCell): { icon: LucideIcon; iconClass?: string } {
  if (cell.deferred && isStaleCell(cell)) {
    return { icon: CirclePause, iconClass: "text-muted-foreground" };
  }
  return CELL_STATUS[cell.status];
}

/** What the board's filters can pick: a status, or the drafts a person chose to wait on. */
export type BoardFilter = CellStatus | "deferred";

/**
 * Whether these filters leave out the drafts a person chose to wait on: a stale status, or a severity alone
 * (which means the work to do). "Deferred" is where those drafts are. The one rule behind `cellFilter` and the
 * board's note that says some drafts are not shown.
 */
export function leavesOutDeferred(filter: BoardFilter | null, severity: Severity | null): boolean {
  return filter === null ? severity !== null : filter !== "deferred" && isStaleStatus(filter);
}

/**
 * Whether a cell passes the status and severity filters (`null`: that filter is off), or `null` when neither
 * is on. A stale status (or a severity alone) leaves out the cells a person chose to wait on (`leavesOutDeferred`),
 * so deferring a draft takes it off the "Needs update" view; "Deferred" is where they are. A severity then
 * narrows either view. The status and the severity are the API's: this only compares them.
 */
export function cellFilter(
  filter: BoardFilter | null,
  severity: Severity | null,
): ((cell: BoardCell) => boolean) | null {
  if (filter === null && severity === null) return null;
  const skipDeferred = leavesOutDeferred(filter, severity);
  return (cell) => {
    if (filter === "deferred") {
      if (!cell.deferred) return false;
    } else if (filter !== null) {
      if (cell.status !== filter) return false;
    } else if (!isStaleCell(cell)) {
      return false;
    }
    if (skipDeferred && cell.deferred) return false;
    return severity === null || cell.severity === severity;
  };
}

/** The columns of one audience, in the order the API sent them. */
export interface ColumnGroup {
  audience: BoardColumn["audience"];
  label: string;
  columns: BoardColumn[];
}

const AUDIENCE_LABELS = { internal: "Internal", external: "External" } as const;

/**
 * The board's columns grouped by audience, a group at the position of its first column. An asset type that is
 * not defined yet has no audience, so its group says so. The order inside a group is the API's.
 */
export function groupColumns(columns: BoardColumn[]): ColumnGroup[] {
  const groups = new Map<BoardColumn["audience"], BoardColumn[]>();
  for (const column of columns) {
    groups.set(column.audience, [...(groups.get(column.audience) ?? []), column]);
  }
  return [...groups].map(([audience, members]) => ({
    audience,
    label: audience ? AUDIENCE_LABELS[audience] : "Not defined yet",
    columns: members,
  }));
}

/** The cells by solution and asset, for a lookup per grid position. A position with no cell is outside the plan. */
export function indexCells(cells: BoardCell[]): Map<string, Map<string, BoardCell>> {
  const bySolution = new Map<string, Map<string, BoardCell>>();
  for (const cell of cells) {
    const row = bySolution.get(cell.solution_id) ?? new Map<string, BoardCell>();
    row.set(cell.asset_key, cell);
    bySolution.set(cell.solution_id, row);
  }
  return bySolution;
}

/** A draft the signed-in person can approve or ask changes to now: what "Ready for my review" lists. */
export const isMyReview = (cell: BoardCell): boolean =>
  cell.can_review && cell.status === "ready_for_review";

/**
 * "Ready for review, by Priya, 5 minutes ago": the cell's tooltip and accessible name. For an approved draft or
 * one sent back it names the reviewer instead ("Changes requested, by Pat, 5 minutes ago"), because that is who
 * the drafter needs to ask. A stale draft (S37) says how severe it is, whether it is deferred and who changed
 * what it was written from ("Needs update, major, changed by Pat, 5 minutes ago"): that is who to ask about it.
 */
export function cellDescription(cell: BoardCell): string {
  if (isStaleCell(cell)) return [cell.label, ...staleDetail(cell)].join(", ");
  const decided =
    (cell.status === "approved" || cell.status === "changes_requested") && cell.reviewed_by;
  const [who, when] = decided
    ? [cell.reviewed_by, cell.reviewed_at]
    : [cell.drafted_by, cell.drafted_at];
  const by = [who ? `by ${who.display_name}` : null, when ? relativeTime(when) : null]
    .filter(Boolean)
    .join(", ");
  return by ? `${cell.label}, ${by}` : cell.label;
}
