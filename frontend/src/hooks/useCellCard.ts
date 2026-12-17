import { useCallback, useEffect, useRef, useState } from "react";
import type { BoardCell, BoardColumn } from "@/api/types";

/** How long the card stays after the pointer leaves a cell, so the pointer can cross the gap onto the card. */
const HIDE_DELAY_MS = 150;

/** The cell a card is open for, and the element it is anchored to. */
export interface CardTarget {
  anchor: HTMLElement;
  cell: BoardCell;
  column: BoardColumn;
}

/**
 * The state of the board's one hover and focus card (WCAG 1.4.13). It opens when the pointer enters a cell or
 * the cell gets keyboard focus, closes when focus or the pointer leaves (after a short delay, so the pointer can
 * move onto the card, which then stays open), and closes at once on Esc. Esc is dismissal: the card stays shut
 * until the pointer or focus comes back to a cell. One card for the whole board, not one per cell.
 */
export function useCellCard() {
  const [target, setTarget] = useState<CardTarget | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  const cancel = useCallback(() => {
    clearTimeout(timer.current);
    timer.current = undefined;
  }, []);
  const show = useCallback(
    (next: CardTarget) => {
      cancel();
      setTarget(next);
    },
    [cancel],
  );
  const hide = useCallback(() => {
    cancel();
    setTarget(null);
  }, [cancel]);
  const hideSoon = useCallback(() => {
    cancel();
    timer.current = setTimeout(() => setTarget(null), HIDE_DELAY_MS);
  }, [cancel]);

  const open = target !== null;
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") hide();
    };
    // A scroll moves the cell out from under a card that is placed in viewport coordinates.
    const onScroll = () => hide();
    document.addEventListener("keydown", onKey);
    window.addEventListener("scroll", onScroll, true);
    return () => {
      document.removeEventListener("keydown", onKey);
      window.removeEventListener("scroll", onScroll, true);
    };
  }, [open, hide]);
  useEffect(() => cancel, [cancel]);

  return { target, show, hide, hideSoon, hold: cancel };
}
