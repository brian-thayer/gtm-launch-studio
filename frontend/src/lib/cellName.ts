import type { BoardCell, BoardColumn } from "@/api/types";
import { approvedBy } from "@/lib/approvers";
import { cellDescription } from "@/lib/board";

/**
 * A cell's accessible name: the asset, its file type, the status with who and when (`cellDescription`), who
 * approves it and, when the person can decide on it, "You can review it". The hover and focus card says the
 * same, so a status is never told by colour or an icon alone.
 */
export function cellName(cell: BoardCell, column: BoardColumn): string {
  const parts = [
    column.name,
    column.primary_format_label,
    cellDescription(cell),
    approvedBy(column.approver_roles),
    cell.can_review ? "You can review it" : null,
  ].filter(Boolean);
  return `${parts.join(". ")}.`;
}
