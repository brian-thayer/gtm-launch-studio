import { useEffect, useRef, useState } from "react";
import { getRouteApi } from "@tanstack/react-router";
import { LayoutGrid } from "lucide-react";
import type { Board, BoardColumn, BoardRow, LaunchGenerateResult, Severity } from "@/api/types";
import { BrandIcon, EmptyState } from "@/components/brand";
import { Check } from "@/components/imports/Check";
import { BoardKey, BoardMatrix } from "@/components/launches/BoardMatrix";
import { BoardSummary } from "@/components/launches/BoardSummary";
import {
  DraftMissingDialog,
  REVIEW_BEFORE_NEXT,
  SkippedList,
} from "@/components/launches/DraftMissingDialog";
import { ErrorAlert, FieldLabel, PermissionNote } from "@/components/solutions/shared";
import { UpdateDraftsDialog, type UpdateSelection } from "@/components/launches/UpdateDraftsDialog";
import { WhoApprovesWhat } from "@/components/launches/WhoApprovesWhat";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { useBoard, useDraftMissing, useUpdateDrafts } from "@/hooks/useBoard";
import { can, useMe } from "@/hooks/useMe";
import {
  cellFilter,
  groupColumns,
  isMyReview,
  leavesOutDeferred,
  type BoardFilter,
  type BoardSearch,
} from "@/lib/board";
import { rememberBoardSearch } from "@/lib/boardFilters";
import { errorMessage } from "@/lib/errors";
import { isStaleCell, SEVERITIES, SEVERITY_LABEL, UPDATE_FLOORS } from "@/lib/freshness";
import { plural } from "@/lib/text";

const launchRoute = getRouteApi("/authenticated/launches/$launchId");

const GENERATE_NOTE_ID = "board-generate-permission";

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
 * The status filter: one labelled select with the API's count in each option ("Ready for review (7)"), and
 * "All statuses". Choosing one keeps the solutions that have a cell in it. A status with no cell can't be
 * chosen (unless it is the one already chosen), as the chips it replaces could not.
 */
function StatusSelect({
  board,
  value,
  onChange,
}: {
  board: Board;
  value: BoardFilter | null;
  onChange: (status: BoardFilter | null) => void;
}) {
  // A draft a person chose to wait on keeps its status, so the API's counts include it; a stale status leaves
  // it out (it is work that waits) and "Deferred" is where it is. The API has no count for it.
  const anyDeferred = board.cells.some((cell) => cell.deferred);
  return (
    <div className="w-52 space-y-1">
      <FieldLabel htmlFor="board-status">Status</FieldLabel>
      <Select
        id="board-status"
        value={value ?? ""}
        onChange={(event) => onChange((event.target.value || null) as BoardFilter | null)}
      >
        <option value="">All statuses</option>
        {board.summary.counts_by_status.map((part) => (
          <option
            key={part.status}
            value={part.status}
            disabled={part.count === 0 && value !== part.status}
          >
            {part.label} ({part.count})
          </option>
        ))}
        {(anyDeferred || value === "deferred") && <option value="deferred">Deferred</option>}
      </Select>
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
  // The filters live in the address (`?status=&severity=&mine=&q=`, validated by the route), so a link, a reload
  // and the way back from a solution restore them. A change replaces the entry: it is a view, not a place.
  const route = launchRoute.useSearch();
  const navigate = launchRoute.useNavigate();
  const filter: BoardFilter | null = route.status ?? null;
  const severity: Severity | null = route.severity ?? null;
  const mine = route.mine === true;
  const setFilters = (patch: Partial<BoardSearch>) => {
    void navigate({ search: (previous) => ({ ...previous, ...patch }), replace: true });
  };
  // What the address says now is what the solution page's breadcrumb brings back, whether a person set it here
  // or opened the board from a link that carried it.
  useEffect(() => {
    rememberBoardSearch(launchId, {
      status: route.status,
      severity: route.severity,
      mine: route.mine,
      q: route.q,
    });
  }, [launchId, route.status, route.severity, route.mine, route.q]);
  const setFilter = (status: BoardFilter | null) => setFilters({ status: status ?? undefined });
  const setSeverity = (next: Severity | null) => setFilters({ severity: next ?? undefined });
  const setMine = (on: boolean) => setFilters({ mine: on ? true : undefined });
  // "Update drafts" starts on the drafts that moved most, and leaves out the ones a person chose to wait on.
  const [floor, setFloor] = useState<Severity>(UPDATE_FLOORS[0]!.value);
  const [withDeferred, setWithDeferred] = useState(false);
  // The text in the box is kept here and sent to the address as it changes: a controlled input that waits for
  // the router to answer would move the caret.
  const [search, setSearch] = useState(route.q ?? "");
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
      <BoardSummary board={data} onReviewMine={() => setMine(true)} />
      <div className="flex flex-wrap items-end gap-3">
        <div className="w-64 space-y-1">
          <FieldLabel htmlFor="board-search">Search solutions</FieldLabel>
          <Input
            id="board-search"
            value={search}
            onChange={(event) => {
              setSearch(event.target.value);
              setFilters({ q: event.target.value === "" ? undefined : event.target.value });
            }}
            placeholder="Name or Aha! reference"
          />
        </div>
        <StatusSelect board={data} value={filter} onChange={setFilter} />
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
      <WhoApprovesWhat columns={data.columns} />
      {data.columns.length > 0 && <BoardKey />}
      <BoardMatrix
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
