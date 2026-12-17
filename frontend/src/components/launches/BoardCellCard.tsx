import { useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { StatusChip } from "@/components/launches/StatusChip";
import type { CardTarget } from "@/hooks/useCellCard";
import { approvedBy } from "@/lib/approvers";
import { cellByline, cellChip } from "@/lib/board";
import { cellText } from "@/lib/freshness";

const CARD_WIDTH = 288;
const MARGIN = 8;

/**
 * The words behind a cell's icon, laid out: the asset and its file, who approves it, the status with its
 * severity, who drafted or reviewed it and when, and what a click does. It says what the cell's accessible name
 * says, so a screen reader needs nothing from it (`aria-hidden`; focus never enters it). It is a portal on the
 * page, because the table that holds the cell would clip it, and it is placed in viewport coordinates: below
 * the cell, or above it when there is no room.
 */
export function BoardCellCard({
  target,
  onPointerEnter,
  onPointerLeave,
}: {
  target: CardTarget;
  onPointerEnter: () => void;
  onPointerLeave: () => void;
}) {
  const { anchor, cell, column } = target;
  const ref = useRef<HTMLDivElement>(null);
  const [place, setPlace] = useState<{ left: number; top: number } | null>(null);

  useLayoutEffect(() => {
    const card = ref.current;
    if (!card) return;
    const box = anchor.getBoundingClientRect();
    const height = card.offsetHeight;
    const left = Math.min(
      Math.max(box.left + box.width / 2 - CARD_WIDTH / 2, MARGIN),
      Math.max(window.innerWidth - CARD_WIDTH - MARGIN, MARGIN),
    );
    const below = box.bottom + 4;
    const top =
      below + height > window.innerHeight - MARGIN ? Math.max(box.top - height - 4, MARGIN) : below;
    setPlace({ left, top });
  }, [anchor, cell, column]);

  const { icon, chipClass, spin } = cellChip(cell);
  const byline = cellByline(cell);
  const approvers = approvedBy(column.approver_roles);
  return createPortal(
    <div
      ref={ref}
      aria-hidden
      data-testid="board-cell-card"
      onPointerEnter={onPointerEnter}
      onPointerLeave={onPointerLeave}
      style={{
        position: "fixed",
        left: place?.left ?? 0,
        top: place?.top ?? 0,
        width: CARD_WIDTH,
        // Measured first, then placed: it is not seen at the corner of the window for a frame.
        visibility: place ? "visible" : "hidden",
      }}
      className="z-50 space-y-1 rounded-lg border border-foreground bg-popover p-3 text-left text-xs leading-relaxed text-popover-foreground shadow-lg"
    >
      <p className="text-sm font-bold">{column.name}</p>
      {column.primary_format_label && (
        <p>
          <span className="mr-1.5 rounded border px-1.5 font-semibold text-muted-foreground">
            {column.primary_format ? `.${column.primary_format}` : ""}
          </span>
          {column.primary_format_label}
        </p>
      )}
      {approvers && <p className="text-muted-foreground">{approvers}</p>}
      <hr className="my-1.5 border-border" />
      <p className="flex items-center gap-2 font-medium">
        <StatusChip status={cell.status} icon={icon} chipClass={chipClass} spin={spin} size="sm" />
        {cellText(cell)}
      </p>
      {byline && <p>{byline}</p>}
      {cell.can_review && <p className="font-bold">You can review this draft.</p>}
      <p className="pt-1 text-muted-foreground">
        {cell.version_id ? "Select to open the draft." : "Select to open the plan."}
      </p>
    </div>,
    document.body,
  );
}
