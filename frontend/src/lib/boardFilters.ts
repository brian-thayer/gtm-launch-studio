import type { BoardSearch } from "@/lib/board";

/**
 * The board filters each launch was last left with, kept for as long as the page is open. The filters live in
 * the board's address (`?status=&severity=&mine=&q=`), so a link or the Back button restores them; this is for
 * the way back through a solution's breadcrumb, whose link to the launch is built on a page that does not know
 * them. Nothing is stored on disk and nothing leaves the browser.
 */
const remembered = new Map<string, BoardSearch>();

/** Remember the filters a launch's board has now (an empty set forgets them). */
export function rememberBoardSearch(launchId: string, search: BoardSearch): void {
  const { status, severity, mine, q } = search;
  if (status === undefined && severity === undefined && mine === undefined && q === undefined) {
    remembered.delete(launchId);
  } else {
    remembered.set(launchId, { status, severity, mine, q });
  }
}

/** Forget every launch's filters: the next person to sign in on this tab starts clean. */
export function forgetBoardSearches(): void {
  remembered.clear();
}

/** The filters to open a launch's board with: the ones it was last left with, or none. */
export function recalledBoardSearch(launchId: string): BoardSearch {
  return remembered.get(launchId) ?? {};
}
