import type { BoardCell, CellStatus, FreshnessSummary, Severity } from "@/api/types";
import { relativeTime } from "@/lib/time";

/**
 * The words for the API's severity keys. Presentation only: the API decides whether a draft is minor, moderate
 * or major (from `config/freshness.yaml`), and this file never ranks, counts or compares them. Written as a
 * `Record<Severity, ...>` so a severity the API adds is a compile error until it has a word.
 */
export const SEVERITY_LABEL: Record<Severity, string> = {
  minor: "Minor",
  moderate: "Moderate",
  major: "Major",
};

/**
 * How many dots a severity wears next to a board cell's icon: one, two or three. Presentation only (the API
 * decides the severity); the dots are decoration, and the severity is also in the cell's words.
 */
export const SEVERITY_DOTS: Record<Severity, number> = { minor: 1, moderate: 2, major: 3 };

/** The severities in the order the filter lists them (the order of the record above). */
export const SEVERITIES = Object.keys(SEVERITY_LABEL) as Severity[];

/** The two board statuses that mean "the facts changed under this draft": they wear their severity. */
const STALE_STATUSES: ReadonlySet<CellStatus> = new Set<CellStatus>([
  "needs_update",
  "approved_needs_update",
]);

export const isStaleStatus = (status: CellStatus): boolean => STALE_STATUSES.has(status);

/** A cell whose draft's facts changed and that nobody kept: the ones that carry a severity and can be deferred. */
export const isStaleCell = (cell: BoardCell): boolean => isStaleStatus(cell.status);

/**
 * What a cell says in the grid. A stale cell says its status and its severity ("Needs update · Minor",
 * "Approved, needs update · Major"). One a person chose to wait on says "Deferred" first, with the severity, so
 * the grid never mixes up work to do with work that waits. Every other status is the API's label.
 */
export function cellText(cell: BoardCell): string {
  if (!isStaleCell(cell)) return cell.label;
  const severity = cell.severity ? SEVERITY_LABEL[cell.severity] : null;
  return [cell.deferred ? "Deferred" : cell.label, severity].filter(Boolean).join(" · ");
}

/**
 * What a draft's freshness summary says in a badge: "Needs update · Minor", or "Update deferred · Minor" once a
 * person chose to wait. `null` for a draft that is up to date. From the API's `freshness`, never recomputed.
 */
export function freshnessBadge(summary: FreshnessSummary): string | null {
  if (!summary.stale) return null;
  return [
    summary.deferred ? "Update deferred" : "Needs update",
    summary.severity ? SEVERITY_LABEL[summary.severity] : null,
  ]
    .filter(Boolean)
    .join(" · ");
}

/**
 * The tail of a stale cell's tooltip and accessible name: its severity, whether it is deferred and who changed
 * what it was written from, and when ("major, deferred, changed by Pat, 5 minutes ago"). Empty for a fresh cell.
 */
export function staleDetail(cell: BoardCell): string[] {
  if (!isStaleCell(cell)) return [];
  const who = cell.last_change_by ? `changed by ${cell.last_change_by.display_name}` : "changed";
  return [
    cell.severity ? SEVERITY_LABEL[cell.severity].toLowerCase() : null,
    cell.deferred ? "deferred" : null,
    cell.stale_since ? `${who}, ${relativeTime(cell.stale_since)}` : null,
  ].filter((part): part is string => part !== null);
}

/**
 * What "Update drafts" can be asked to cover, as the API's `min_severity`. The first is the default: the drafts
 * that moved most. "Every stale draft" sends the lowest severity, which the API reads as all of them.
 */
export const UPDATE_FLOORS: ReadonlyArray<{ value: Severity; label: string }> = [
  { value: "moderate", label: "Moderate and major" },
  { value: "major", label: "Major only" },
  { value: "minor", label: "Every stale draft" },
];
