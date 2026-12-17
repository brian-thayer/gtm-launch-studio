import type { LucideIcon } from "lucide-react";
import type { CellStatus } from "@/api/types";
import { CELL_STATUS, SPIN } from "@/lib/board";
import { cn } from "@/lib/utils";

/**
 * A status as an icon on a tinted chip: what a board cell, the summary's status list and its table of roles all
 * draw. The icon's shape says the status (the tint is a second cue and never the only one), and the words are
 * beside it in a list, in the cell's accessible name or in the hover and focus card, so the chip itself is
 * decoration (`aria-hidden`). A deferred draft passes its own `icon` and `chipClass`.
 */
export function StatusChip({
  status,
  icon,
  chipClass,
  spin,
  size = "md",
  className,
}: {
  status: CellStatus;
  icon?: LucideIcon;
  chipClass?: string;
  spin?: boolean;
  /** `md` is a grid cell's 30 px chip; `sm` is the 22 px chip of the key and the summary. */
  size?: "md" | "sm";
  className?: string;
}) {
  const style = CELL_STATUS[status];
  const Icon = icon ?? style.icon;
  const spinning = spin ?? style.spin ?? false;
  return (
    <span
      aria-hidden
      data-status={status}
      className={cn(
        "inline-flex shrink-0 items-center justify-center",
        size === "md" ? "size-[30px] rounded-lg" : "size-[22px] rounded-md",
        chipClass ?? style.chipClass,
        className,
      )}
    >
      <Icon className={cn(size === "md" ? "size-[18px]" : "size-3.5", spinning && SPIN)} />
    </span>
  );
}
