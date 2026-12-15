import {
  Ban,
  CircleDashed,
  CircleDot,
  Loader2,
  MessageSquareMore,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  XCircle,
  type LucideIcon,
} from "lucide-react";
import type { BoardCell, BoardColumn, CellStatus } from "@/api/types";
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
 * the drafter needs to ask.
 */
export function cellDescription(cell: BoardCell): string {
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
