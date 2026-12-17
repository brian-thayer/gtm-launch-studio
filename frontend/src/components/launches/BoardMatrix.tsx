import { useEffect, useId, useMemo, useRef, useState } from "react";
import { Link } from "@tanstack/react-router";
import { ChevronDown, ChevronRight, Globe, Star } from "lucide-react";
import type { Board, BoardCell, BoardColumn, BoardRow } from "@/api/types";
import { Check } from "@/components/imports/Check";
import { BoardCellButton, SeverityDots } from "@/components/launches/BoardCellButton";
import { BoardCellCard } from "@/components/launches/BoardCellCard";
import { StatusChip } from "@/components/launches/StatusChip";
import { Badge } from "@/components/ui/badge";
import { useCellCard } from "@/hooks/useCellCard";
import { useMe } from "@/hooks/useMe";
import { columnLabel, columnTitle } from "@/lib/approvers";
import {
  DEFERRED_STATUS,
  groupColumnsByApprover,
  groupRowsByTier,
  indexCells,
  isMyReview,
  NOT_DEFINED_LABEL,
  NOT_IN_PLAN,
} from "@/lib/board";
import { plural } from "@/lib/text";
import { formatDateTime } from "@/lib/time";
import { cn } from "@/lib/utils";
import { roleNames } from "@/lib/review";

// The widths of the grid, in px. Fifteen columns of 44 px, the checkbox and the solution fit the 976 px a
// 1280 px window leaves for the page; from the 16th column a cell is 40 px (the chip is 30 px, so it still
// fits), and 17 columns still fit. A launch past that scrolls sideways inside the grid's own container.
const SELECT_WIDTH = 28;
const SOLUTION_WIDTH = 240;
const WIDE_CELL = 44;
const NARROW_CELL = 40;
const WIDE_UP_TO = 15;
const FOLDED_WIDTH = 24;

/** The header checkbox of the selection column. It is "mixed" while only some of the rows shown are ticked. */
function SelectAll({
  checked,
  mixed,
  onChange,
}: {
  checked: boolean;
  mixed: boolean;
  onChange: (checked: boolean) => void;
}) {
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (ref.current) ref.current.indeterminate = mixed;
  }, [mixed]);
  return (
    <input
      ref={ref}
      type="checkbox"
      aria-label="Select all solutions shown"
      className="size-4 accent-primary"
      checked={checked}
      onChange={(event) => onChange(event.target.checked)}
    />
  );
}

/** Two lines: the solution's name (a link to it), then its Aha! reference and whether the last import changed it. */
function SolutionHeader({ row }: { row: BoardRow }) {
  return (
    <div className="space-y-0.5">
      <Link
        to="/solutions/$solutionId"
        params={{ solutionId: row.solution_id }}
        className="font-medium text-primary underline underline-offset-4"
      >
        {row.name}
      </Link>
      {(row.aha_reference || row.changed_in_last_import) && (
        <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-muted-foreground">
          {row.aha_reference && <span className="font-mono">{row.aha_reference}</span>}
          {row.changed_in_last_import && (
            <Badge
              variant="outline"
              className="px-1.5 text-[11px]"
              title={
                row.last_import_at ? `Imported ${formatDateTime(row.last_import_at)}` : undefined
              }
            >
              Changed in the last import
            </Badge>
          )}
        </div>
      )}
    </div>
  );
}

/** What sits under an asset's name: its file type, and a mark for the foundation and for an external audience. */
function ColumnMeta({ column }: { column: BoardColumn }) {
  const shared = column.approver_roles.slice(1);
  return (
    <td className="h-11 border-b p-0 pt-[3px] text-center align-top">
      {column.primary_format && (
        <span className="inline-block rounded border px-1 text-[10.5px] font-semibold text-muted-foreground">
          <span aria-hidden>.{column.primary_format}</span>
          <span className="sr-only">{column.primary_format_label}</span>
        </span>
      )}
      <span className="mt-[3px] flex min-h-3.5 justify-center gap-[3px] text-muted-foreground">
        {column.foundation && (
          <>
            <Star aria-hidden className="size-[13px]" />
            <span className="sr-only">Foundation</span>
          </>
        )}
        {column.audience === "external" && (
          <>
            <Globe aria-hidden className="size-[13px]" />
            <span className="sr-only">External audience</span>
          </>
        )}
        {shared.length > 0 && <span className="sr-only">Also approved by {roleNames(shared)}</span>}
      </span>
    </td>
  );
}

/** The key to what a cell shows beyond the summary's list of statuses. A list, so a screen reader reads it once. */
export function BoardKey() {
  return (
    <ul
      aria-label="Key to the board"
      className="flex flex-wrap items-center gap-x-4 gap-y-1.5 rounded-md border bg-muted/30 px-3 py-2 text-xs"
    >
      <li className="inline-flex items-center gap-1.5">
        <StatusChip status="needs_update" size="sm" {...DEFERRED_STATUS} />
        Deferred
      </li>
      <li className="inline-flex items-center gap-1.5">
        <StatusChip status="not_available" size="sm" />
        Not available
      </li>
      <li className="inline-flex items-center gap-1.5">
        <SeverityDots count={1} /> Minor <SeverityDots count={2} /> Moderate{" "}
        <SeverityDots count={3} /> Major
      </li>
      <li className="inline-flex items-center gap-1.5">
        <StatusChip
          status="ready_for_review"
          size="sm"
          className="outline-2 outline-offset-1 outline-primary"
        />
        Outlined: you can review it
      </li>
      <li className="inline-flex items-center gap-1.5">
        <span aria-hidden>&ndash;</span>
        {NOT_IN_PLAN}
      </li>
      <li className="inline-flex items-center gap-1.5">
        <Star aria-hidden className="size-3.5" />
        Foundation
      </li>
      <li className="inline-flex items-center gap-1.5">
        <Globe aria-hidden className="size-3.5" />
        External audience
      </li>
    </ul>
  );
}

/**
 * The launch's solutions by assets. The columns are grouped by the role that approves them (the role the
 * signed-in person holds is marked "You") and each is a rotated name over its file type; the rows are grouped
 * under a tier heading that folds. A cell is an icon (`BoardCellButton`); its words are in its accessible name
 * and in one hover and focus card. Everything shown is the API's: a status, a severity, a label, a role.
 *
 * The asset types that are not defined yet have only "not available" cells and nothing to act on, so their
 * columns are folded behind a button on their header until a person opens them. A cell is 44 px, or 40 px from
 * the 16th column. When the grid is still wider than its container it scrolls inside it: the header then sticks
 * to that container and not to the page, which is the cost of an opt-in view.
 */
export function BoardMatrix({
  board,
  rows,
  matches,
  mine,
  picked,
  onPick,
}: {
  board: Board;
  rows: BoardRow[];
  /** The status and severity filters as a test of one cell (`null`: none is on). Matching cells are marked. */
  matches: ((cell: BoardCell) => boolean) | null;
  /** The "Ready for my review" filter is on: those cells are marked. */
  mine: boolean;
  picked: Set<string>;
  onPick: (picked: Set<string>) => void;
}) {
  const { data: me } = useMe();
  const myRoles = new Set((me?.role_info ?? []).map((role) => role.key));
  const card = useCellCard();
  const ids = useId();
  const endId = `${ids}-end`;
  const descriptionId = `${ids}-description`;

  const groups = useMemo(() => groupColumnsByApprover(board.columns), [board.columns]);
  const defined = groups.filter((group) => group.role !== null);
  const undefinedGroup = groups.find((group) => group.role === null);
  const [unfolded, setUnfolded] = useState(false);
  const columns = [
    ...defined.flatMap((group) => group.columns),
    ...(undefinedGroup && unfolded ? undefinedGroup.columns : []),
  ];
  const folded = undefinedGroup !== undefined && !unfolded;
  const cellWidth = columns.length > WIDE_UP_TO ? NARROW_CELL : WIDE_CELL;
  const total =
    SELECT_WIDTH + SOLUTION_WIDTH + columns.length * cellWidth + (folded ? FOLDED_WIDTH : 0);
  const span = 2 + columns.length + (folded ? 1 : 0);

  const cells = useMemo(() => indexCells(board.cells), [board.cells]);
  // The card shows the cell as the board has it now, so a draft that finishes while the card is open updates it,
  // and it goes when its cell is gone (a filter, or a plan that changed).
  const openCell = card.target
    ? cells.get(card.target.cell.solution_id)?.get(card.target.cell.asset_key)
    : undefined;
  const tiers = useMemo(() => groupRowsByTier(rows, board.by_tier), [rows, board.by_tier]);
  const [collapsed, setCollapsed] = useState<ReadonlySet<string>>(new Set());
  const toggleTier = (key: string) => {
    const next = new Set(collapsed);
    if (!next.delete(key)) next.add(key);
    setCollapsed(next);
  };

  // Scrolls sideways only when the grid is wider than the room it has: an element that scrolls takes the sticky
  // header away from the page, so a grid that fits must not be one.
  const wrap = useRef<HTMLDivElement>(null);
  const [scrolls, setScrolls] = useState(false);
  useEffect(() => {
    const element = wrap.current;
    if (!element || typeof ResizeObserver === "undefined") return;
    const measure = () => setScrolls(element.clientWidth > 0 && element.clientWidth < total);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, [total]);

  // "All solutions shown" is the rows that are drawn: a tier that is folded keeps its ticks, and the header
  // checkbox neither adds nor removes them.
  const drawn = tiers
    .filter((group) => !collapsed.has(group.key ?? "none"))
    .flatMap((group) => group.rows);
  const allOn = drawn.length > 0 && drawn.every((row) => picked.has(row.solution_id));
  const someOn = drawn.some((row) => picked.has(row.solution_id));
  const setRow = (id: string, on: boolean) => {
    const next = new Set(picked);
    if (on) next.add(id);
    else next.delete(id);
    onPick(next);
  };
  const setAll = (on: boolean) => {
    const next = new Set(picked);
    for (const row of drawn) {
      if (on) next.add(row.solution_id);
      else next.delete(row.solution_id);
    }
    onPick(next);
  };

  return (
    <>
      <a
        href={`#${endId}`}
        onClick={(event) => {
          event.preventDefault();
          document.getElementById(endId)?.focus();
        }}
        className="sr-only rounded-md bg-background px-3 py-2 text-sm font-medium text-primary underline focus:not-sr-only focus:absolute focus:z-30 focus:outline-3 focus:outline-foreground"
      >
        Skip the board
      </a>
      <p id={descriptionId} className="sr-only">
        {`${plural(rows.length, "solution")} by ${plural(columns.length, "asset")}, grouped by the role that approves them. Each cell is a link to the draft, or to the plan when there is no draft.`}
      </p>
      {/* `relative`: the visually hidden texts in the cells are absolutely positioned, and without a positioned
          parent they would sit outside the scrolling container and widen the page. */}
      <div ref={wrap} className={cn("relative", scrolls && "overflow-x-auto")}>
        <table
          aria-label="Launch board"
          aria-describedby={descriptionId}
          className="border-separate border-spacing-0 text-sm"
          style={{ tableLayout: "fixed", width: total }}
        >
          <colgroup>
            <col style={{ width: SELECT_WIDTH }} />
            <col style={{ width: SOLUTION_WIDTH }} />
            {columns.map((column) => (
              <col key={column.asset_key} style={{ width: cellWidth }} />
            ))}
            {folded && <col style={{ width: FOLDED_WIDTH }} />}
          </colgroup>
          <thead className="sticky top-0 z-20 bg-background">
            <tr>
              <th rowSpan={3} scope="col" className="border-b bg-background p-0 align-bottom">
                <SelectAll checked={allOn} mixed={someOn && !allOn} onChange={setAll} />
              </th>
              <th
                rowSpan={3}
                scope="col"
                className="border-b bg-background py-1 pr-2 pl-1 text-left align-bottom font-semibold"
              >
                Solution
              </th>
              {defined.map((group) => {
                const yours = group.role !== null && myRoles.has(group.role.key);
                return (
                  <th
                    key={group.role?.key}
                    scope="colgroup"
                    colSpan={group.columns.length}
                    className={cn(
                      "h-[38px] border-l px-1 text-center text-[13px] font-semibold",
                      yours ? "bg-primary/10" : "bg-background",
                    )}
                  >
                    {group.label}
                    {yours && (
                      <Badge variant="secondary" className="ml-1.5">
                        You
                      </Badge>
                    )}
                  </th>
                );
              })}
              {undefinedGroup &&
                (unfolded ? (
                  <th
                    scope="colgroup"
                    colSpan={undefinedGroup.columns.length}
                    className="h-[38px] border-l bg-background px-1 text-center text-[13px] font-semibold"
                  >
                    <button
                      type="button"
                      aria-expanded
                      onClick={() => setUnfolded(false)}
                      className="inline-flex items-center gap-1 rounded font-semibold focus-visible:outline-3 focus-visible:outline-foreground"
                    >
                      <ChevronDown aria-hidden className="size-3.5" />
                      {NOT_DEFINED_LABEL} ({undefinedGroup.columns.length})
                    </button>
                  </th>
                ) : (
                  <th
                    scope="col"
                    rowSpan={3}
                    className="border-b border-l bg-background p-0 align-bottom"
                  >
                    <button
                      type="button"
                      aria-expanded={false}
                      onClick={() => setUnfolded(true)}
                      className="inline-block rotate-180 rounded px-1 py-1 text-xs font-semibold whitespace-nowrap text-muted-foreground [writing-mode:vertical-rl] focus-visible:outline-3 focus-visible:outline-foreground"
                    >
                      {NOT_DEFINED_LABEL} ({undefinedGroup.columns.length})
                    </button>
                  </th>
                ))}
            </tr>
            <tr>
              {columns.map((column) => (
                <th
                  key={column.asset_key}
                  scope="col"
                  // The deliverable and who approves it: the tooltip says both, and the accessible name adds the
                  // approvers to the visible text (S46b).
                  title={columnTitle(column)}
                  aria-label={columnLabel(column)}
                  className="h-[146px] p-0 pt-1.5 pb-0.5 align-bottom font-semibold"
                >
                  <div className="inline-block h-[136px] rotate-180 text-left text-[12.5px] leading-[1.15] [writing-mode:vertical-rl]">
                    {column.name}
                  </div>
                </th>
              ))}
            </tr>
            <tr>
              {columns.map((column) => (
                <ColumnMeta key={column.asset_key} column={column} />
              ))}
            </tr>
          </thead>
          {tiers.map((group) => {
            const key = group.key ?? "none";
            const bodyId = `${ids}-tier-${key}`;
            const open = !collapsed.has(key);
            return (
              <tbody key={key} id={bodyId}>
                <tr>
                  <th
                    scope="rowgroup"
                    colSpan={span}
                    className="border-b bg-muted/50 px-2 py-1.5 text-left text-[13px]"
                  >
                    <button
                      type="button"
                      aria-expanded={open}
                      aria-controls={bodyId}
                      onClick={() => toggleTier(key)}
                      className="inline-flex items-center gap-1.5 rounded font-bold focus-visible:outline-3 focus-visible:outline-foreground"
                    >
                      {open ? (
                        <ChevronDown aria-hidden className="size-4" />
                      ) : (
                        <ChevronRight aria-hidden className="size-4" />
                      )}
                      {group.label}{" "}
                      <span className="font-normal text-muted-foreground">
                        {plural(group.rows.length, "solution")}
                      </span>
                    </button>
                  </th>
                </tr>
                {open &&
                  group.rows.map((row) => (
                    <tr key={row.solution_id}>
                      <td className="border-b p-0 text-center">
                        <Check
                          checked={picked.has(row.solution_id)}
                          onChange={(on) => setRow(row.solution_id, on)}
                          hiddenLabel={`Select ${row.name}`}
                        />
                      </td>
                      <th
                        scope="row"
                        className="border-b py-1 pr-2 pl-1 text-left align-middle font-normal"
                      >
                        <SolutionHeader row={row} />
                      </th>
                      {columns.map((column) => {
                        const cell = cells.get(row.solution_id)?.get(column.asset_key);
                        return (
                          <BoardCellButton
                            key={column.asset_key}
                            cell={cell}
                            column={column}
                            card={card}
                            highlight={
                              (matches !== null && cell !== undefined && matches(cell)) ||
                              (mine && cell !== undefined && isMyReview(cell))
                            }
                          />
                        );
                      })}
                      {folded && <td aria-hidden className="border-b" />}
                    </tr>
                  ))}
              </tbody>
            );
          })}
          {rows.length === 0 && (
            <tbody>
              <tr>
                <td colSpan={span} className="p-3 text-center text-muted-foreground">
                  No solutions match these filters
                </td>
              </tr>
            </tbody>
          )}
        </table>
      </div>
      <p id={endId} tabIndex={-1} className="sr-only">
        End of the launch board
      </p>
      {card.target && openCell && card.target.anchor.isConnected && (
        <BoardCellCard
          target={{ ...card.target, cell: openCell }}
          onPointerEnter={card.hold}
          onPointerLeave={card.hideSoon}
        />
      )}
    </>
  );
}
