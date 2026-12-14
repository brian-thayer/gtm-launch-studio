import { TriangleAlert } from "lucide-react";
import { useId } from "react";
import type { LaunchPreviewGroup } from "@/api/types";
import { Check } from "@/components/imports/Check";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useLaunch, useLaunches } from "@/hooks/useLaunches";
import { useMe } from "@/hooks/useMe";
import { canManageLaunch } from "@/lib/launches";
import { groupName, targetFromValue, targetValue, type GroupChoice } from "@/lib/imports";

const plural = (count: number, noun: string) => `${count} ${noun}${count === 1 ? "" : "s"}`;

/**
 * Saving the group's Aha! value as a name of the launch it goes to, so the next file finds it. Only an owner of
 * that launch can; the API refuses it otherwise and the import writes nothing, so the box says so up front.
 */
function SaveAlias({
  group,
  launchId,
  checked,
  onChange,
}: {
  group: LaunchPreviewGroup;
  launchId: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  const { data: me } = useMe();
  const detail = useLaunch(launchId).data;
  const owner = detail ? canManageLaunch(me, detail.members) : false;
  // Not built from the group's name: that has spaces, and an ID with a space is two tokens to `aria-describedby`.
  const hint = useId();
  return (
    <div className="space-y-1">
      <Check
        checked={checked && owner}
        onChange={onChange}
        disabled={!owner}
        describedBy={owner ? undefined : hint}
        hiddenLabel={`for ${groupName(group)}`}
      >
        Save as an Aha! launch name
      </Check>
      {!owner && (
        <p id={hint} className="text-xs text-muted-foreground">
          Only a launch owner can save a launch name. Ask the launch owner.
        </p>
      )}
    </div>
  );
}

function GroupRow({
  group,
  choice,
  onChange,
}: {
  group: LaunchPreviewGroup;
  choice: GroupChoice;
  onChange: (choice: GroupChoice) => void;
}) {
  const launches = useLaunches();
  const { target } = choice;
  // A new target starts with "Save as an Aha! launch name" unticked. Saving a name needs ownership of the
  // launch it goes to, and a tick given for another launch must not follow the group to one the person
  // doesn't own: the box would look unticked while the import still asked for it, and the API refuses it.
  const retarget = (next: GroupChoice["target"]) =>
    onChange({ ...choice, target: next, saveAlias: false });
  const name = groupName(group);
  const { match } = group;
  // A value that is not a launch name (a backlog bucket or a blank) has no launch to warn about.
  const warn = !group.conforms && group.normalized !== "" && match.kind !== "non_launch";
  const alreadyKnown =
    target.kind === "launch" &&
    (match.kind === "exact" || match.kind === "alias") &&
    match.launch_id === target.launchId;
  const suggest =
    match.kind === "near" && match.launch_id && match.launch_name && group.member
      ? { launchId: match.launch_id, name: match.launch_name }
      : null;
  const outsider = match.launch_name && !group.member ? match.launch_name : null;

  return (
    <TableRow>
      <TableCell className="max-w-56 align-top whitespace-normal">
        <p className="font-medium break-words">{name}</p>
        {warn && (
          <Badge variant="outline" className="mt-1">
            <TriangleAlert aria-hidden />
            Naming warning
          </Badge>
        )}
        {warn && (
          <p className="mt-1 text-xs text-muted-foreground">
            This name doesn't follow the launch naming pattern.
          </p>
        )}
      </TableCell>
      <TableCell className="align-top">{plural(group.row_count, "row")}</TableCell>
      <TableCell className="min-w-64 space-y-2 align-top whitespace-normal">
        <Select
          aria-label={`Select a launch for ${name}`}
          value={targetValue(target)}
          onChange={(event) => retarget(targetFromValue(event.target.value, group))}
        >
          {launches.data?.map((launch) => (
            <option key={launch.id} value={`launch:${launch.id}`}>
              {launch.name}
            </option>
          ))}
          {group.normalized !== "" && <option value="create">Create launch {name}</option>}
          <option value="skip">Skip these rows</option>
        </Select>
        {suggest && !(target.kind === "launch" && target.launchId === suggest.launchId) && (
          <p className="flex flex-wrap items-center gap-2 text-sm">
            Looks like {suggest.name}
            <Button
              size="sm"
              variant="outline"
              aria-label={`Use ${suggest.name} for ${name}`}
              onClick={() => retarget({ kind: "launch", launchId: suggest.launchId })}
            >
              Use {suggest.name}
            </Button>
          </p>
        )}
        {outsider && (
          <p className="text-sm text-muted-foreground">
            Matches {outsider}, which you are not in. Ask its owner to add you.
          </p>
        )}
        {target.kind === "launch" && group.normalized !== "" && !alreadyKnown && (
          <SaveAlias
            group={group}
            launchId={target.launchId}
            checked={choice.saveAlias}
            onChange={(saveAlias) => onChange({ ...choice, saveAlias })}
          />
        )}
        {target.kind === "create" && (
          <p className="text-xs text-muted-foreground">You become the owner of the new launch.</p>
        )}
      </TableCell>
    </TableRow>
  );
}

/** Step 2: each launch name in the file goes to a launch, a new launch or nowhere. Nothing is matched for you except an exact name or a saved one. */
export function MatchStep({
  groups,
  choices,
  onChange,
}: {
  groups: LaunchPreviewGroup[];
  choices: Record<string, GroupChoice>;
  onChange: (key: string, choice: GroupChoice) => void;
}) {
  return (
    <Table aria-label="Launch groups">
      <TableHeader>
        <TableRow>
          <TableHead>Aha! launch name</TableHead>
          <TableHead>Rows</TableHead>
          <TableHead>Import into</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {groups.map((group) => (
          <GroupRow
            key={group.normalized}
            group={group}
            choice={choices[group.normalized]!}
            onChange={(choice) => onChange(group.normalized, choice)}
          />
        ))}
      </TableBody>
    </Table>
  );
}
