import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "@tanstack/react-router";
import { LayoutGrid } from "lucide-react";
import type {
  Board,
  BoardCell,
  BoardColumn,
  BoardRow,
  LaunchGenerateResult,
  Severity,
} from "@/api/types";
import { BrandIcon, EmptyState } from "@/components/brand";
import { Check } from "@/components/imports/Check";
import {
  DraftMissingDialog,
  REVIEW_BEFORE_NEXT,
  SkippedList,
} from "@/components/launches/DraftMissingDialog";
import { ErrorAlert, FieldLabel, PermissionNote } from "@/components/solutions/shared";
import { UpdateDraftsDialog, type UpdateSelection } from "@/components/launches/UpdateDraftsDialog";
import { WhoApprovesWhat } from "@/components/launches/WhoApprovesWhat";
import { StatusLabel } from "@/components/StatusLabel";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useBoard, useDraftMissing, useUpdateDrafts } from "@/hooks/useBoard";
import { can, useMe } from "@/hooks/useMe";
import { columnLabel, columnTitle } from "@/lib/approvers";
import {
  cellDescription,
  cellFilter,
  cellIcon,
  groupColumns,
  indexCells,
  isMyReview,
  leavesOutDeferred,
  type BoardFilter,
} from "@/lib/board";
import { errorMessage } from "@/lib/errors";
import { cellText, isStaleCell, SEVERITIES, SEVERITY_LABEL, UPDATE_FLOORS } from "@/lib/freshness";
import { plural } from "@/lib/text";
import { formatDateTime } from "@/lib/time";
import { cn } from "@/lib/utils";

const GENERATE_NOTE_ID = "board-generate-permission";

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

/** One grid position. A solution whose plan lacks the asset has no cell: "(None)". */
function GridCell({
  cell,
  column,
  highlight,
}: {
  cell: BoardCell | undefined;
  column: BoardColumn;
  highlight: boolean;
}) {
  if (!cell) return <TableCell className="align-top text-muted-foreground">(None)</TableCell>;
  const { icon, iconClass } = cellIcon(cell);
  const description = cellDescription(cell);
  return (
    <TableCell className={cn("align-top", highlight && "ring-2 ring-primary/50 ring-inset")}>
      <Link
        to="/solutions/$solutionId"
        params={{ solutionId: cell.solution_id }}
        // A draft opens in the Drafts tab. A cell with none has nothing to open there, so it opens the plan,
        // where the asset is drafted or retried.
        search={cell.version_id ? { tab: "drafts", asset: column.asset_key } : { tab: "plan" }}
        title={description}
        aria-label={description}
        className="underline-offset-4 hover:underline"
      >
        <StatusLabel label={cellText(cell)} icon={icon} className={iconClass} />
      </Link>
    </TableCell>
  );
}

function SolutionHeader({ row }: { row: BoardRow }) {
  return (
    <div className="space-y-1">
      <Link
        to="/solutions/$solutionId"
        params={{ solutionId: row.solution_id }}
        className="font-medium text-primary underline underline-offset-4"
      >
        {row.name}
      </Link>
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <Badge variant={row.tier_label ? "secondary" : "outline"}>
          {row.tier_label ?? "No tier set"}
        </Badge>
        {row.aha_reference && <span className="font-mono">{row.aha_reference}</span>}
      </div>
      {row.changed_in_last_import && (
        <Badge
          variant="outline"
          title={row.last_import_at ? `Imported ${formatDateTime(row.last_import_at)}` : undefined}
        >
          Changed in the last import
        </Badge>
      )}
    </div>
  );
}

/** Choose which assets a launch-wide draft covers. Nothing ticked means every asset. */
function AssetPicker({
  columns,
  picked,
  onChange,
}: {
  columns: BoardColumn[];
  picked: Set<string>;
  onChange: (picked: Set<string>) => void;
}) {
  const toggle = (key: string, on: boolean) => {
    const next = new Set(picked);
    if (on) next.add(key);
    else next.delete(key);
    onChange(next);
  };
  return (
    <details className="rounded-md border px-3 py-2 text-sm">
      <summary className="cursor-pointer">
        Assets to draft: {picked.size === 0 ? "all" : `${picked.size} selected`}
      </summary>
      <fieldset className="mt-2 space-y-3">
        <legend className="sr-only">Assets to draft</legend>
        {groupColumns(columns).map((group) => (
          <div key={group.label} className="space-y-1">
            <p className="eyebrow">{group.label}</p>
            {group.columns.map((column) => (
              <Check
                key={column.asset_key}
                checked={picked.has(column.asset_key)}
                onChange={(on) => toggle(column.asset_key, on)}
              >
                {column.name}
              </Check>
            ))}
          </div>
        ))}
      </fieldset>
    </details>
  );
}

/**
 * The status filter: one chip per status with the API's count (`summary`), and "All". Choosing one keeps the
 * solutions that have a cell in it.
 */
function StatusFilter({
  board,
  value,
  onChange,
}: {
  board: Board;
  value: BoardFilter | null;
  onChange: (status: BoardFilter | null) => void;
}) {
  // A draft a person chose to wait on keeps its status, so the API's counts include it; the chips for a stale
  // status leave it out (it is work that waits) and "Deferred" is where it is. The API has no count for it.
  const anyDeferred = board.cells.some((cell) => cell.deferred);
  return (
    <div role="group" aria-label="Filter by status" className="flex flex-wrap items-center gap-2">
      <Button
        size="sm"
        variant={value === null ? "default" : "outline"}
        aria-pressed={value === null}
        onClick={() => onChange(null)}
      >
        All
      </Button>
      {board.summary.counts_by_status.map((part) => (
        <Button
          key={part.status}
          size="sm"
          variant={value === part.status ? "default" : "outline"}
          aria-pressed={value === part.status}
          disabled={part.count === 0 && value !== part.status}
          onClick={() => onChange(value === part.status ? null : part.status)}
        >
          {part.label}: {part.count}
        </Button>
      ))}
      {(anyDeferred || value === "deferred") && (
        <Button
          size="sm"
          variant={value === "deferred" ? "default" : "outline"}
          aria-pressed={value === "deferred"}
          onClick={() => onChange(value === "deferred" ? null : "deferred")}
        >
          Deferred
        </Button>
      )}
    </div>
  );
}

/**
 * The severity filter: shown once a draft is stale. A severity is the API's word for how out of date a draft
 * is; choosing one keeps the solutions that have a stale cell at it. With no status chosen it means the work to
 * do, so a deferred draft is left out; with "Deferred" it narrows the deferred ones.
 */
function SeverityFilter({
  value,
  onChange,
}: {
  value: Severity | null;
  onChange: (severity: Severity | null) => void;
}) {
  return (
    <div role="group" aria-label="Filter by severity" className="flex flex-wrap items-center gap-2">
      <Button
        size="sm"
        variant={value === null ? "default" : "outline"}
        aria-pressed={value === null}
        onClick={() => onChange(null)}
      >
        Any severity
      </Button>
      {SEVERITIES.map((severity) => (
        <Button
          key={severity}
          size="sm"
          variant={value === severity ? "default" : "outline"}
          aria-pressed={value === severity}
          onClick={() => onChange(value === severity ? null : severity)}
        >
          {SEVERITY_LABEL[severity]}
        </Button>
      ))}
    </div>
  );
}

/**
 * "Ready for my review: n": keeps the solutions that have a draft the signed-in person can decide on. The count
 * is the API's (`summary.ready_for_my_review`), and a cell counts for it when the API says `can_review` and its
 * status is ready for review. It combines with the status filter.
 */
function ReviewFilter({
  board,
  on,
  onChange,
}: {
  board: Board;
  on: boolean;
  onChange: (on: boolean) => void;
}) {
  const count = board.summary.ready_for_my_review;
  return (
    <Button
      size="sm"
      variant={on ? "default" : "outline"}
      aria-pressed={on}
      disabled={count === 0 && !on}
      onClick={() => onChange(!on)}
    >
      Ready for my review: {count}
    </Button>
  );
}

function BoardGrid({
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
  const groups = groupColumns(board.columns);
  const columns = groups.flatMap((group) => group.columns);
  const cells = useMemo(() => indexCells(board.cells), [board.cells]);
  const allOn = rows.length > 0 && rows.every((row) => picked.has(row.solution_id));
  const someOn = rows.some((row) => picked.has(row.solution_id));

  const setRow = (id: string, on: boolean) => {
    const next = new Set(picked);
    if (on) next.add(id);
    else next.delete(id);
    onPick(next);
  };
  const setAll = (on: boolean) => {
    const next = new Set(picked);
    for (const row of rows) {
      if (on) next.add(row.solution_id);
      else next.delete(row.solution_id);
    }
    onPick(next);
  };

  return (
    <Table aria-label="Launch board">
      <TableHeader>
        <TableRow>
          <TableHead rowSpan={2} scope="col" className="sticky left-0 z-20 w-10 bg-background">
            <SelectAll checked={allOn} mixed={someOn && !allOn} onChange={setAll} />
          </TableHead>
          <TableHead
            rowSpan={2}
            scope="col"
            className="sticky left-10 z-20 min-w-56 bg-background align-bottom"
          >
            Solution
          </TableHead>
          {groups.map((group) => (
            <TableHead
              key={group.label}
              scope="colgroup"
              colSpan={group.columns.length}
              className="border-l text-center"
            >
              {group.label}
            </TableHead>
          ))}
        </TableRow>
        <TableRow>
          {columns.map((column) => (
            <TableHead
              key={column.asset_key}
              scope="col"
              // The deliverable and who approves it: the tooltip says both, and the accessible name adds the
              // approvers to the visible text (S46b). The header's text is unchanged.
              title={columnTitle(column)}
              aria-label={columnLabel(column)}
              className="min-w-36 align-bottom whitespace-normal"
            >
              {column.name}
              {column.foundation && (
                <Badge variant="outline" className="ml-2">
                  Foundation
                </Badge>
              )}
            </TableHead>
          ))}
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((row) => (
          <TableRow key={row.solution_id}>
            <TableCell className="sticky left-0 z-10 w-10 bg-background align-top">
              <Check
                checked={picked.has(row.solution_id)}
                onChange={(on) => setRow(row.solution_id, on)}
                hiddenLabel={`Select ${row.name}`}
              />
            </TableCell>
            <TableHead
              scope="row"
              className="sticky left-10 z-10 min-w-56 bg-background align-top whitespace-normal"
            >
              <SolutionHeader row={row} />
            </TableHead>
            {columns.map((column) => {
              const cell = cells.get(row.solution_id)?.get(column.asset_key);
              return (
                <GridCell
                  key={column.asset_key}
                  cell={cell}
                  column={column}
                  highlight={
                    (matches !== null && cell !== undefined && matches(cell)) ||
                    (mine && cell !== undefined && isMyReview(cell))
                  }
                />
              );
            })}
          </TableRow>
        ))}
        {rows.length === 0 && (
          <TableRow>
            <TableCell colSpan={columns.length + 2} className="text-center text-muted-foreground">
              No solutions match these filters
            </TableCell>
          </TableRow>
        )}
      </TableBody>
    </Table>
  );
}

/**
 * The launch's solutions by assets, as the API computed it: a status for every asset a solution's plan asks
 * for ("(None)" where the plan has none), filters by status, severity and name, and two launch-wide actions for
 * the solutions and assets ticked (all when none are): "Draft missing assets" and, once a draft is stale,
 * "Update drafts" (S37: the stale drafts at or above a severity, written again from what changed). Each first
 * asks the API to count, then confirms. Nothing here decides a status, a severity or a count. While a cell is
 * drafting, `useBoard` reads the board again.
 */
export function BoardTab({ launchId }: { launchId: string }) {
  const { data: me } = useMe();
  const canGenerate = can(me, "asset:generate");
  const board = useBoard(launchId);
  const count = useDraftMissing(launchId);
  const update = useUpdateDrafts(launchId);
  const [filter, setFilter] = useState<BoardFilter | null>(null);
  const [severity, setSeverity] = useState<Severity | null>(null);
  const [mine, setMine] = useState(false);
  // "Update drafts" starts on the drafts that moved most, and leaves out the ones a person chose to wait on.
  const [floor, setFloor] = useState<Severity>(UPDATE_FLOORS[0]!.value);
  const [withDeferred, setWithDeferred] = useState(false);
  const [search, setSearch] = useState("");
  const [pickedRows, setPickedRows] = useState<Set<string>>(new Set());
  const [pickedAssets, setPickedAssets] = useState<Set<string>>(new Set());
  const [asked, setAsked] = useState<{
    preview: LaunchGenerateResult;
    request: { solutionIds?: string[]; assetKeys?: string[] };
  } | null>(null);
  const [outcome, setOutcome] = useState<{
    message: string;
    skipped: LaunchGenerateResult["skipped"];
    /** The API's `review_first`: a big launch, so the next batch should wait for a look at this one. */
    review?: boolean;
  } | null>(null);
  const [askedUpdate, setAskedUpdate] = useState<{
    preview: LaunchGenerateResult;
    selection: UpdateSelection;
  } | null>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const updateOpener = useRef<HTMLButtonElement>(null);

  if (board.isPending) return <p role="status">Loading board...</p>;
  if (board.isError) return <ErrorAlert>{errorMessage(board.error, "load the board")}</ErrorAlert>;
  const data = board.data;

  if (data.rows.length === 0) {
    return (
      <EmptyState
        icon={<BrandIcon slot="drafts" fallback={LayoutGrid} />}
        title="No solutions on the board yet"
        description="Import an Aha! export or create a solution in the Solutions tab. Set a tier on each to plan its assets."
      />
    );
  }

  const names = new Map(data.rows.map((row) => [row.solution_id, row.name]));
  const needle = search.trim().toLowerCase();
  const cellsOf = (row: BoardRow) =>
    data.cells.filter((cell) => cell.solution_id === row.solution_id);
  const matches = cellFilter(filter, severity);
  const shown = data.rows.filter(
    (row) =>
      (!needle ||
        row.name.toLowerCase().includes(needle) ||
        (row.aha_reference ?? "").toLowerCase().includes(needle)) &&
      (matches === null || cellsOf(row).some(matches)) &&
      (!mine || cellsOf(row).some(isMyReview)),
  );
  const anyStale = data.cells.some(isStaleCell);
  const anyDeferred = data.cells.some((cell) => cell.deferred);
  const hidesDeferred = leavesOutDeferred(filter, severity);

  const solutionIds = data.rows.map((row) => row.solution_id).filter((id) => pickedRows.has(id));
  const assetKeys = data.columns.map((c) => c.asset_key).filter((key) => pickedAssets.has(key));
  const request = {
    solutionIds: solutionIds.length > 0 ? solutionIds : undefined,
    assetKeys: assetKeys.length > 0 ? assetKeys : undefined,
  };
  // A ticked solution that a search or status filter now hides is still drafted, so the page says how many.
  const shownIds = new Set(shown.map((row) => row.solution_id));
  const hidden = solutionIds.filter((id) => !shownIds.has(id)).length;
  const drafting = data.summary.counts_by_status.find((part) => part.status === "drafting")?.count;

  const ask = () => {
    setOutcome(null);
    count.mutate(
      { ...request, dryRun: true },
      {
        onSuccess: (preview) =>
          preview.total > 0
            ? setAsked({ preview, request })
            : setOutcome({
                message:
                  "Nothing to draft. Every planned asset in this selection has a draft or is being drafted.",
                skipped: preview.skipped,
              }),
      },
    );
  };

  const askUpdate = () => {
    setOutcome(null);
    const selection: UpdateSelection = {
      ...request,
      minSeverity: floor,
      includeDeferred: withDeferred,
    };
    update.mutate(
      { ...selection, dryRun: true },
      {
        onSuccess: (preview) =>
          preview.total > 0
            ? setAskedUpdate({ preview, selection })
            : setOutcome({
                message:
                  "Nothing to update. No draft in this selection needs an update at the severity you chose.",
                skipped: preview.skipped,
              }),
      },
    );
  };

  return (
    <div className="space-y-4">
      <WhoApprovesWhat columns={data.columns} />
      <div className="flex flex-wrap items-end gap-3">
        <div className="w-64 space-y-1">
          <FieldLabel htmlFor="board-search">Search solutions</FieldLabel>
          <Input
            id="board-search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Name or Aha! reference"
          />
        </div>
        <StatusFilter board={data} value={filter} onChange={setFilter} />
        {(anyStale || severity !== null) && (
          <SeverityFilter value={severity} onChange={setSeverity} />
        )}
        <ReviewFilter board={data} on={mine} onChange={setMine} />
      </div>
      {hidesDeferred && anyDeferred && (
        <p className="text-sm text-muted-foreground">
          Drafts you deferred are not shown in this view. Select Deferred to see them.
        </p>
      )}

      <div className="flex flex-wrap items-start gap-3">
        <AssetPicker columns={data.columns} picked={pickedAssets} onChange={setPickedAssets} />
        <div className="space-y-1">
          <Button
            ref={opener}
            disabled={!canGenerate || count.isPending}
            aria-describedby={canGenerate ? "board-draft-help" : GENERATE_NOTE_ID}
            onClick={ask}
          >
            {count.isPending ? "Counting drafts..." : "Draft missing assets"}
          </Button>
          <p id="board-draft-help" className="text-xs text-muted-foreground">
            {solutionIds.length > 0
              ? `For the ${plural(solutionIds.length, "solution")} ticked${hidden > 0 ? ` (${hidden} hidden by the filters)` : ""}.`
              : "For every solution in the launch. Tick solutions to choose."}{" "}
            You see the count first.
          </p>
        </div>
      </div>
      {anyStale && (
        <div
          role="group"
          aria-labelledby="board-update-label"
          className="flex flex-wrap items-end gap-3 rounded-md border p-3"
        >
          <p id="board-update-label" className="w-full text-sm font-medium">
            Update drafts
          </p>
          <div className="space-y-1">
            <FieldLabel htmlFor="board-update-floor">Severity to update</FieldLabel>
            <Select
              id="board-update-floor"
              className="w-56"
              value={floor}
              onChange={(event) => setFloor(event.target.value as Severity)}
            >
              {UPDATE_FLOORS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          </div>
          <Check checked={withDeferred} onChange={setWithDeferred}>
            Include deferred drafts
          </Check>
          <div className="space-y-1">
            <Button
              ref={updateOpener}
              disabled={!canGenerate || update.isPending}
              aria-describedby={canGenerate ? "board-update-help" : GENERATE_NOTE_ID}
              onClick={askUpdate}
            >
              {update.isPending ? "Counting updates..." : "Update drafts"}
            </Button>
            <p id="board-update-help" className="text-xs text-muted-foreground">
              For the solutions and assets selected above, or the whole launch when none is. You see
              the count first. A new version starts as ready for review, even for an approved draft.
            </p>
          </div>
        </div>
      )}
      {!canGenerate && (
        <PermissionNote id={GENERATE_NOTE_ID}>
          You can read this board but not generate drafts. Contact your administrator to get access.
        </PermissionNote>
      )}
      {count.isError && <ErrorAlert>{errorMessage(count.error, "count the drafts")}</ErrorAlert>}
      {update.isError && !askedUpdate && (
        <ErrorAlert>{errorMessage(update.error, "count the updates")}</ErrorAlert>
      )}
      <div role="status" className="space-y-1 text-sm">
        {outcome && (
          <>
            <p>{outcome.message}</p>
            {outcome.review && <p>{REVIEW_BEFORE_NEXT}</p>}
            <SkippedList skipped={outcome.skipped} names={names} />
          </>
        )}
        {drafting ? <p>Drafting {plural(drafting, "asset")}. This page updates itself.</p> : null}
      </div>

      {data.columns.length === 0 && (
        <p className="text-sm text-muted-foreground">
          No assets are planned yet. Set a tier on each solution to plan its assets.
        </p>
      )}
      <BoardGrid
        board={data}
        rows={shown}
        matches={matches}
        mine={mine}
        picked={pickedRows}
        onPick={setPickedRows}
      />

      <DraftMissingDialog
        launchId={launchId}
        preview={asked?.preview ?? null}
        request={asked?.request ?? {}}
        names={names}
        onClose={() => setAsked(null)}
        onQueued={(result) => {
          setAsked(null);
          setOutcome({
            message: `Queued ${plural(result.total, "draft")} for ${plural(
              Object.keys(result.counts_by_solution).length,
              "solution",
            )}.`,
            skipped: result.skipped,
            review: result.review_first,
          });
        }}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          opener.current?.focus();
        }}
      />

      <UpdateDraftsDialog
        launchId={launchId}
        preview={askedUpdate?.preview ?? null}
        selection={askedUpdate?.selection ?? { minSeverity: floor, includeDeferred: withDeferred }}
        names={names}
        onClose={() => setAskedUpdate(null)}
        onQueued={(result) => {
          setAskedUpdate(null);
          setOutcome({
            message: `Queued ${plural(result.total, "draft update")} for ${plural(
              Object.keys(result.counts_by_solution).length,
              "solution",
            )}.`,
            skipped: result.skipped,
          });
        }}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          updateOpener.current?.focus();
        }}
      />
    </div>
  );
}
