import type { LucideIcon } from "lucide-react";
import type { ReviewAction, ReviewDecision, ReviewState, RoleRef } from "@/api/types";
import { CELL_STATUS } from "@/lib/board";

/**
 * How a draft's review state looks: the words and an icon, the same icon as the board's cell for that status so
 * the two read alike. The API decides the state and who may change it; this is only its name. A
 * `Record<ReviewState, ...>` makes the compiler list every place that needs a line when the API adds a state.
 */
export const REVIEW_STATE: Record<
  ReviewState,
  { label: string; icon: LucideIcon; iconClass?: string }
> = {
  ready_for_review: { label: "Ready for review", ...CELL_STATUS.ready_for_review },
  changes_requested: { label: "Changes requested", ...CELL_STATUS.changes_requested },
  approved: { label: "Approved", ...CELL_STATUS.approved },
};

/** A decision in the history, as the past tense a reader expects: "Priya approved version 2". */
export const DECISION_PAST: Record<ReviewDecision, string> = {
  approve: "Approved",
  request_changes: "Requested changes",
  reopen: "Reopened the approval",
  keep_current: "Kept the draft as it is",
};

/** What the page says once a decision went through. */
export const DECISION_DONE: Record<ReviewAction, string> = {
  approve: "Draft approved",
  request_changes: "Changes requested",
  reopen: "Approval reopened",
};

/**
 * The roles' labels in one phrase, from the API's own `approver_roles`: "A", "A or B", "A, B, or C". The UI
 * never reads a role key to decide anything: it only prints the labels it was given.
 */
export function roleNames(roles: RoleRef[]): string {
  const labels = roles.map((role) => role.label);
  if (labels.length <= 2) return labels.join(" or ");
  return `${labels.slice(0, -1).join(", ")}, or ${labels.at(-1)}`;
}
