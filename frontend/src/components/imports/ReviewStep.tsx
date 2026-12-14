import { useId, useState } from "react";
import {
  CircleAlert,
  CircleCheck,
  CircleMinus,
  CirclePlus,
  RefreshCw,
  Replace,
  type LucideIcon,
} from "lucide-react";
import type { LaunchPreviewGroup, LaunchPreviewRow } from "@/api/types";
import { Check } from "@/components/imports/Check";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useTiers } from "@/hooks/useCatalog";
import { useLaunches } from "@/hooks/useLaunches";
import { groupName, resolveRow, type GroupChoice, type RowChoice } from "@/lib/imports";

const PAGE_SIZE = 25;

const plural = (count: number, noun: string) => `${count} ${noun}${count === 1 ? "" : "s"}`;

// Each match is a word and an icon, never a colour alone.
const MATCH: Record<LaunchPreviewRow["match"], { label: string; icon: LucideIcon }> = {
  new: { label: "New", icon: CirclePlus },
  update: { label: "Update", icon: RefreshCw },
  reference_changed: { label: "Reference changed", icon: Replace },
  unchanged: { label: "No changes", icon: CircleCheck },
  conflict: { label: "Conflict", icon: CircleAlert },
  missing_id: { label: "Missing Solution ID", icon: CircleMinus },
};

function factsText({ added, changed, retired }: LaunchPreviewRow["facts"]) {
  const parts = [
    added && `${added} added`,
    changed && `${changed} changed`,
    retired && `${retired} retired`,
  ].filter(Boolean);
  return parts.length > 0 ? parts.join(", ") : "No fact changes";
}

function RowLine({
  row,
  group,
  choice,
  choices,
  onRow,
}: {
  row: LaunchPreviewRow;
  group: LaunchPreviewGroup;
  choice: GroupChoice;
  choices: RowChoice | undefined;
  onRow: (patch: RowChoice) => void;
}) {
  const { tierLabel } = useTiers();
  const resolved = resolveRow(row, group, choice.target, choices);
  const { label, icon: Icon } = MATCH[row.match];
  const reasonId = `row-reason-${row.index}`;

  return (
    <TableRow>
      <TableCell className="align-top">
        <Check
          checked={resolved.include}
          disabled={Boolean(row.blocked_reason)}
          describedBy={row.blocked_reason ? reasonId : undefined}
          onChange={(include) => onRow({ include })}
          hiddenLabel={`Import ${row.label}`}
        />
      </TableCell>
      <TableCell className="align-top font-mono text-xs">
        {row.aha_solution_id ?? "(None)"}
      </TableCell>
      <TableCell className="align-top">{row.aha_reference ?? "(None)"}</TableCell>
      <TableCell className="max-w-56 align-top font-medium whitespace-normal">
        {row.label}
      </TableCell>
      <TableCell className="align-top whitespace-normal">
        <Badge variant="outline">
          <Icon aria-hidden />
          {label}
        </Badge>
        {row.blocked_reason && (
          <p id={reasonId} className="mt-1 text-xs text-muted-foreground">
            {row.blocked_reason}
          </p>
        )}
      </TableCell>
      <TableCell className="align-top whitespace-normal">{factsText(row.facts)}</TableCell>
      <TableCell className="align-top whitespace-normal">
        {resolved.moves ? (
          <div className="space-y-1">
            <p className="text-xs text-muted-foreground">
              Moves from {row.current_launch_name ?? "no launch"}
            </p>
            <Check
              checked={resolved.confirmMove}
              onChange={(confirmMove) => onRow({ confirmMove })}
              hiddenLabel={`for ${row.label}`}
            >
              Move to this launch
            </Check>
          </div>
        ) : (
          "(None)"
        )}
      </TableCell>
      <TableCell className="align-top whitespace-normal">
        {resolved.include && row.tier_hint ? (
          <Check
            checked={resolved.applyTier}
            onChange={(applyTier) => onRow({ applyTier })}
            hiddenLabel={`for ${row.label}`}
          >
            Set tier to {tierLabel(row.tier_hint)}
          </Check>
        ) : (
          "(None)"
        )}
      </TableCell>
    </TableRow>
  );
}

/** The rows of one launch group, paged and searched on screen (the file's rows were all read in step 1). */
function GroupTable({
  group,
  choice,
  rows,
  rowChoices,
  onRow,
}: {
  group: LaunchPreviewGroup;
  choice: GroupChoice;
  rows: LaunchPreviewRow[];
  rowChoices: Record<number, RowChoice>;
  onRow: (index: number, patch: RowChoice) => void;
}) {
  const launches = useLaunches();
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(0);
  const name = groupName(group);
  const { target } = choice;
  // The launch the rows go to. A new launch is named from the Aha! value, so it needs no "from".
  const destination =
    target.kind === "launch"
      ? (launches.data?.find((launch) => launch.id === target.launchId)?.name ?? "launch")
      : target.kind === "create"
        ? target.name
        : "";
  const where = target.kind === "create" ? `New launch ${destination}` : destination;

  const needle = query.trim().toLowerCase();
  const shown = needle
    ? rows.filter((row) =>
        [row.label, row.aha_solution_id, row.aha_reference].some((text) =>
          text?.toLowerCase().includes(needle),
        ),
      )
    : rows;
  const pages = Math.max(1, Math.ceil(shown.length / PAGE_SIZE));
  const current = Math.min(page, pages - 1);
  const visible = shown.slice(current * PAGE_SIZE, (current + 1) * PAGE_SIZE);
  // Not built from the group's name: that has spaces, and an ID with a space is two tokens to `aria-labelledby`.
  const headingId = useId();

  return (
    <section aria-labelledby={headingId} className="space-y-2">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h3 id={headingId} className="text-base font-medium">
          {where}
          {destination !== name && (
            <span className="font-normal text-muted-foreground"> from {name}</span>
          )}
        </h3>
        <Input
          type="search"
          className="w-56"
          aria-label={`Search rows from ${name}`}
          placeholder="Search by name or ID"
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setPage(0);
          }}
        />
      </div>
      <Table aria-label={`Rows from ${name}`}>
        <TableHeader>
          <TableRow>
            <TableHead>Import</TableHead>
            <TableHead>Solution ID</TableHead>
            <TableHead>Reference #</TableHead>
            <TableHead>Name</TableHead>
            <TableHead>Match</TableHead>
            <TableHead>Facts</TableHead>
            <TableHead>Launch change</TableHead>
            <TableHead>Tier</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {visible.map((row) => (
            <RowLine
              key={row.index}
              row={row}
              group={group}
              choice={choice}
              choices={rowChoices[row.index]}
              onRow={(patch) => onRow(row.index, patch)}
            />
          ))}
        </TableBody>
      </Table>
      {shown.length === 0 && <p className="text-sm text-muted-foreground">No rows match</p>}
      {shown.length > PAGE_SIZE && (
        <nav aria-label={`Pages of rows from ${name}`} className="flex items-center gap-3 text-sm">
          <Button
            size="sm"
            variant="outline"
            disabled={current === 0}
            onClick={() => setPage(current - 1)}
          >
            Previous page
          </Button>
          <span>
            Rows {current * PAGE_SIZE + 1}–{current * PAGE_SIZE + visible.length} of {shown.length}
          </span>
          <Button
            size="sm"
            variant="outline"
            disabled={current >= pages - 1}
            onClick={() => setPage(current + 1)}
          >
            Next page
          </Button>
        </nav>
      )}
    </section>
  );
}

/** Step 3: one table per launch group that is not skipped. Blocked rows can't be ticked and say why. */
export function ReviewStep({
  groups,
  rows,
  choices,
  rowChoices,
  onRow,
}: {
  groups: LaunchPreviewGroup[];
  rows: LaunchPreviewRow[];
  choices: Record<string, GroupChoice>;
  rowChoices: Record<number, RowChoice>;
  onRow: (index: number, patch: RowChoice) => void;
}) {
  const imported = groups.filter((group) => choices[group.normalized]?.target.kind !== "skip");
  const skipped = groups.filter((group) => choices[group.normalized]?.target.kind === "skip");
  return (
    <div className="space-y-6">
      {imported.map((group) => (
        <GroupTable
          key={group.normalized}
          group={group}
          choice={choices[group.normalized]!}
          rows={rows.filter((row) => row.group === group.normalized)}
          rowChoices={rowChoices}
          onRow={onRow}
        />
      ))}
      {skipped.length > 0 && (
        <p className="text-sm text-muted-foreground">
          Skipped, not imported:{" "}
          {skipped
            .map((group) => `${groupName(group)} (${plural(group.row_count, "row")})`)
            .join(", ")}
        </p>
      )}
    </div>
  );
}
