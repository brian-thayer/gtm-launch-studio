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
import type {
  BoardCell,
  BoardColumn,
  BoardRow,
  CellStatus,
  Readiness,
  RoleRef,
  Severity,
  TierSummary,
} from "@/api/types";
import { isStaleCell, isStaleStatus, SEVERITIES, staleDetail } from "@/lib/freshness";
import { relativeTime } from "@/lib/time";

/** A spinning icon, still when the person asked for less motion. */
export const SPIN = "animate-spin motion-reduce:animate-none";

/**
 * How each cell status looks: an icon (the text is the API's `label`), the theme token of its bar segment and
 * the chip it sits on in the board's grid and key. A chip is a tint with near-black icon on it (15 to 16:1 on
 * the tints, 6:1 for the muted one) and the shape of the icon says the status, so colour is never the only cue;
 * "to draft" is a dashed outline on white. Presentation only: what a status means, and how many cells have it,
 * is the API's. `Record<CellStatus, ...>` makes the compiler list every place that needs a line when the API
 * adds a status.
 */
export const CELL_STATUS: Record<
  CellStatus,
  { icon: LucideIcon; iconClass?: string; barClass: string; chipClass: string; spin?: boolean }
> = {
  not_available: { icon: Ban, barClass: "bg-border", chipClass: "bg-muted text-muted-foreground" },
  to_draft: {
    icon: CircleDashed,
    barClass: "bg-muted-foreground/70",
    chipClass:
      "border-[1.5px] border-dashed border-muted-foreground/70 bg-background text-muted-foreground",
  },
  drafting: {
    icon: Loader2,
    iconClass: SPIN,
    barClass: "bg-primary",
    chipClass: "bg-primary/15 text-foreground",
    spin: true,
  },
  draft_failed: {
    icon: XCircle,
    iconClass: "text-destructive",
    barClass: "bg-destructive",
    chipClass: "bg-destructive/15 text-foreground",
  },
  ready_for_review: {
    icon: CircleDot,
    barClass: "bg-primary/60",
    chipClass: "bg-primary/15 text-foreground",
  },
  changes_requested: {
    icon: MessageSquareMore,
    iconClass: "text-warning",
    barClass: "bg-warning",
    chipClass: "bg-warning/30 text-foreground",
  },
  approved: {
    icon: ShieldCheck,
    barClass: "bg-success",
    chipClass: "bg-success/45 text-foreground",
  },
  // S37: the facts a draft was written from changed. Not done, so these never share the success colour.
  needs_update: {
    icon: RefreshCw,
    iconClass: "text-warning",
    barClass: "bg-warning/70",
    chipClass: "bg-warning/30 text-foreground",
  },
  approved_needs_update: {
    icon: ShieldAlert,
    iconClass: "text-warning",
    barClass: "bg-warning",
    chipClass: "bg-warning/30 text-foreground",
  },
};

/** The statuses a readiness bar draws: every one with cells, but "not available", which the API does not count as plannable. */
export const drawnParts = (readiness: Readiness) =>
  readiness.counts_by_status.filter((part) => part.status !== "not_available" && part.count > 0);

/** The chip of a deferred draft: a pause on the muted tint, so work to do and work that waits never look alike. */
export const DEFERRED_STATUS = { icon: CirclePause, chipClass: "bg-muted text-muted-foreground" };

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

/** The chip of one cell: its status's, except that a stale draft a person chose to wait on shows a pause. */
export function cellChip(cell: BoardCell): { icon: LucideIcon; chipClass: string; spin: boolean } {
  const deferred = cell.deferred && isStaleCell(cell);
  const { spin } = CELL_STATUS[cell.status];
  return {
    icon: cellIcon(cell).icon,
    chipClass: deferred ? DEFERRED_STATUS.chipClass : CELL_STATUS[cell.status].chipClass,
    spin: !deferred && (spin ?? false),
  };
}

/** What the board's filters can pick: a status, or the drafts a person chose to wait on. */
export type BoardFilter = CellStatus | "deferred";

/** Every value the status filter can have, for the address: the API's statuses and "deferred". */
const BOARD_FILTERS = [...(Object.keys(CELL_STATUS) as CellStatus[]), "deferred"] as BoardFilter[];

/** The board's filters as the launch route keeps them in the address (`?status=&severity=&mine=&q=`). */
export interface BoardSearch {
  status?: BoardFilter;
  severity?: Severity;
  mine?: true;
  q?: string;
}

/**
 * Reads the board's filters out of a route's search params. A value the board does not know is dropped, so a
 * hand-edited address falls back to no filter. The router parses a value that looks like JSON (`q=2027` is the
 * number 2027, `mine=true` the boolean), so a number is a search text too and `mine` is read as a boolean.
 */
export function boardSearch(search: Record<string, unknown>): BoardSearch {
  const text =
    typeof search.q === "string" ? search.q : typeof search.q === "number" ? String(search.q) : "";
  return {
    status: BOARD_FILTERS.find((known) => known === search.status),
    severity: SEVERITIES.find((known) => known === search.severity),
    mine: search.mine === true ? true : undefined,
    q: text === "" ? undefined : text,
  };
}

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

/** The columns one approver role stands behind. `role` is null for the assets nobody approves. */
export interface ApproverGroup {
  role: RoleRef | null;
  label: string;
  columns: BoardColumn[];
}

export const NOT_DEFINED_LABEL = "Not defined yet";

/**
 * The board's columns grouped by the role that approves them, so the columns a person reviews sit together.
 * A group is at the position of its first column, and an asset two roles share goes under the first of them
 * (its header and card name the other). Inside a group the API's order is kept. A column with no approver (an
 * asset type that is not defined yet, or one that has left the catalog) goes in a last group.
 */
export function groupColumnsByApprover(columns: BoardColumn[]): ApproverGroup[] {
  const groups = new Map<string, ApproverGroup>();
  const unapproved: BoardColumn[] = [];
  for (const column of columns) {
    const role = column.approver_roles[0];
    if (!role) {
      unapproved.push(column);
      continue;
    }
    const group = groups.get(role.key) ?? { role, label: role.label, columns: [] };
    group.columns.push(column);
    groups.set(role.key, group);
  }
  const defined = [...groups.values()];
  return unapproved.length === 0
    ? defined
    : [...defined, { role: null, label: NOT_DEFINED_LABEL, columns: unapproved }];
}

/** The solutions of one tier, in the API's row order. `key` is null for "No tier set". */
export interface TierGroup {
  key: string | null;
  label: string;
  rows: BoardRow[];
}

export const NO_TIER_LABEL = "No tier set";

/**
 * The rows grouped by tier, in the order of the API's `by_tier` (the catalog's order, no tier last) with each
 * group's rows in the API's row order. A row whose tier the catalog no longer has reads as no tier, as the API
 * counts it. Groups with no row (after a filter) are left out.
 */
export function groupRowsByTier(rows: BoardRow[], byTier: TierSummary[]): TierGroup[] {
  const groups = new Map<string | null, TierGroup>(
    byTier.map((tier) => [tier.tier_key, { key: tier.tier_key, label: tier.tier_label, rows: [] }]),
  );
  for (const row of rows) {
    const key = row.tier_label ? row.tier_key : null;
    const group = groups.get(key) ?? { key, label: row.tier_label ?? NO_TIER_LABEL, rows: [] };
    group.rows.push(row);
    groups.set(key, group);
  }
  return [...groups.values()].filter((group) => group.rows.length > 0);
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
 * What follows a cell's label in its description: who drafted or reviewed it and when ("by Priya, 5 minutes
 * ago"), or for a stale draft its severity, whether it is deferred and who changed what it was written from
 * ("major, deferred, changed by Pat, 5 minutes ago"). For an approved draft or one sent back it names the
 * reviewer instead of the drafter, because that is who the drafter needs to ask. Empty when there is nothing
 * to add.
 */
function cellDetail(cell: BoardCell): string {
  if (isStaleCell(cell)) return staleDetail(cell).join(", ");
  const decided =
    (cell.status === "approved" || cell.status === "changes_requested") && cell.reviewed_by;
  const [who, when] = decided
    ? [cell.reviewed_by, cell.reviewed_at]
    : [cell.drafted_by, cell.drafted_at];
  return [who ? `by ${who.display_name}` : null, when ? relativeTime(when) : null]
    .filter(Boolean)
    .join(", ");
}

/**
 * "Ready for review, by Priya, 5 minutes ago": the cell's label and what `cellDetail` adds. A stale draft says
 * "Needs update, major, changed by Pat, 5 minutes ago".
 */
export function cellDescription(cell: BoardCell): string {
  const detail = cellDetail(cell);
  return detail ? `${cell.label}, ${detail}` : cell.label;
}

/**
 * The same facts as a sentence for the hover and focus card: "Drafted by Priya, 5 minutes ago", "Approved by
 * Pat, 3 days ago", "Changed by Pat, 5 minutes ago" for a stale draft. Null when the cell has no draft.
 */
export function cellByline(cell: BoardCell): string | null {
  let verb: string;
  let who: { display_name: string } | null;
  let when: string | null;
  if (isStaleCell(cell)) {
    [verb, who, when] = ["Changed", cell.last_change_by, cell.stale_since];
  } else if (cell.status === "approved" && cell.reviewed_by) {
    [verb, who, when] = ["Approved", cell.reviewed_by, cell.reviewed_at];
  } else if (cell.status === "changes_requested" && cell.reviewed_by) {
    [verb, who, when] = ["Changes requested", cell.reviewed_by, cell.reviewed_at];
  } else {
    [verb, who, when] = ["Drafted", cell.drafted_by, cell.drafted_at];
  }
  if (!who && !when) return null;
  return `${verb}${who ? ` by ${who.display_name}` : ""}${when ? `, ${relativeTime(when)}` : ""}`;
}

export const NOT_IN_PLAN = "Not in this solution's plan";
