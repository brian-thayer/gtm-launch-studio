import type { BoardColumn, RoleRef } from "@/api/types";
import { roleNames } from "@/lib/review";

/**
 * "Approved by Product Marketing (PMM)", "Approved by Product Marketing (PMM) or Enablement": the roles are the
 * API's own labels for the asset (`approver_roles`), joined by `roleNames`. Null when nobody is named, which is
 * an asset type that is not defined yet. The UI never reads a role key to decide anything.
 */
export function approvedBy(roles: RoleRef[]): string | null {
  return roles.length > 0 ? `Approved by ${roleNames(roles)}` : null;
}

/**
 * A board column header's tooltip: the file the asset is meant to be, then who approves it. Two sentences get
 * a full stop each, one does not (`docs/ux-content-rules.md`). Undefined when the column has neither.
 */
export function columnTitle(column: BoardColumn): string | undefined {
  const parts = [
    column.primary_format_label ? `Deliverable: ${column.primary_format_label}` : null,
    approvedBy(column.approver_roles),
  ].filter((part): part is string => part !== null);
  if (parts.length === 0) return undefined;
  return parts.length === 1 ? parts[0] : parts.map((part) => `${part}.`).join(" ");
}

/**
 * A column header's accessible name: its visible text, then who approves it. A header with no approver keeps
 * the name its content gives it (undefined here), so only the approvers are added to what is shown.
 */
export function columnLabel(column: BoardColumn): string | undefined {
  const approvers = approvedBy(column.approver_roles);
  if (approvers === null) return undefined;
  return [column.name, column.foundation ? "Foundation" : null, approvers]
    .filter(Boolean)
    .join(", ");
}

/** One asset a role approves, and the other roles that may approve it too. */
export interface ApprovedAsset {
  column: BoardColumn;
  alsoBy: RoleRef[];
}

/** One approver role and the assets of the board it can approve. */
export interface RoleGroup {
  role: RoleRef;
  assets: ApprovedAsset[];
}

/**
 * The board's columns turned around: one group per approver role, in the order roles first appear in the
 * columns, each listing the assets it can approve in the board's order. An asset that two roles may approve is
 * in both groups, with the other role named as `alsoBy`. A column with no approver (an asset type that is not
 * defined yet) is in no group. Pure presentation: the roles are the API's.
 */
export function approverGroups(columns: BoardColumn[]): RoleGroup[] {
  const groups = new Map<string, RoleGroup>();
  for (const column of columns) {
    for (const role of column.approver_roles) {
      const group = groups.get(role.key) ?? { role, assets: [] };
      group.assets.push({
        column,
        alsoBy: column.approver_roles.filter((other) => other.key !== role.key),
      });
      groups.set(role.key, group);
    }
  }
  return [...groups.values()];
}
