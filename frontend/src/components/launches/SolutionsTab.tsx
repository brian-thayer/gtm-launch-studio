import { useRef, useState } from "react";
import { Link } from "@tanstack/react-router";
import { Layers } from "lucide-react";
import type { Solution } from "@/api/types";
import { BrandIcon, EmptyState } from "@/components/brand";
import { MoveSolutionDialog } from "@/components/launches/MoveSolutionDialog";
import { CreateSolutionDialog } from "@/components/solutions/CreateSolutionDialog";
import { ErrorAlert, PermissionNote } from "@/components/solutions/shared";
import { TierSelect } from "@/components/solutions/TierSelect";
import { Button } from "@/components/ui/button";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useTiers } from "@/hooks/useCatalog";
import { can, useMe } from "@/hooks/useMe";
import { useSetTier, useSolutions } from "@/hooks/useSolutions";
import { errorMessage } from "@/lib/errors";
import { formatDateTime, relativeTime } from "@/lib/time";

/**
 * The tier of one solution, set from the table. It is a select and a button, like the Plan tab, and not a
 * select that saves on change: arrowing through a native select would send a request (and write an audit
 * event) for every option it passes. Same API call as the Plan tab; it starts no drafts.
 */
function TierCell({
  solution,
  disabled,
  noPermissionId,
}: {
  solution: Solution;
  disabled: boolean;
  noPermissionId: string;
}) {
  const { tierLabel } = useTiers();
  const setTier = useSetTier(solution.id);
  const [choice, setChoice] = useState<string | null>(null);
  const value = choice ?? solution.tier_key ?? "";

  return (
    <div className="space-y-1">
      <div className="flex items-center gap-2">
        <div className="w-40">
          <TierSelect
            ariaLabel={`Select a tier for ${solution.name}`}
            value={value}
            onChange={setChoice}
            disabled={disabled}
            describedBy={disabled ? noPermissionId : undefined}
          />
        </div>
        <Button
          size="sm"
          variant="outline"
          aria-label={`Set tier for ${solution.name}`}
          disabled={disabled || setTier.isPending || !value || value === solution.tier_key}
          aria-describedby={disabled ? noPermissionId : undefined}
          onClick={() => setTier.mutate(value, { onSuccess: () => setChoice(null) })}
        >
          {setTier.isPending ? "Setting tier..." : "Set tier"}
        </Button>
      </div>
      {setTier.isError && <ErrorAlert>{errorMessage(setTier.error, "set tier")}</ErrorAlert>}
      {setTier.isSuccess && (
        <p role="status" className="text-xs">
          Tier set to {tierLabel(setTier.variables)}
        </p>
      )}
    </div>
  );
}

/**
 * The solutions in one launch, read from the solutions list (the launch's own endpoint only creates). A tier is
 * set here with the same call as the Plan tab, a solution is created in the launch, and it can be moved to
 * another launch. `canManage` (the launch's owner or an administrator) decides the Move button: the backend
 * checks it again.
 */
export function SolutionsTab({
  launchId,
  canManage,
  managePermissionId,
}: {
  launchId: string;
  canManage: boolean;
  /** The id of the page's note about who can manage the launch. */
  managePermissionId: string;
}) {
  const { data: me } = useMe();
  const solutions = useSolutions();
  const canWrite = can(me, "context:write");
  const inLaunch = (solutions.data ?? []).filter((solution) => solution.launch_id === launchId);

  const [moving, setMoving] = useState<Solution | null>(null);
  // Said after a move, because the row is gone and the dialog is closed.
  const [moved, setMoved] = useState<string | null>(null);
  const opener = useRef<HTMLElement | null>(null);

  // Radix returns focus to a dialog's own trigger, and this dialog (shared by every row) has none: focus goes
  // back to the button that opened it, or to the heading when that row is gone.
  const restoreFocus = (event: Event) => {
    event.preventDefault();
    (opener.current?.isConnected
      ? opener.current
      : document.getElementById("launch-solutions-heading")
    )?.focus();
  };

  return (
    <div className="space-y-6">
      {!canWrite && (
        <PermissionNote id="launch-solutions-permission">
          You can read this launch's solutions but not change them. Contact your administrator to
          get access.
        </PermissionNote>
      )}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="launch-solutions-heading" tabIndex={-1} className="text-xl outline-none">
          Solutions
        </h2>
        {/* Always here, never in the empty state: creating the first solution swaps the empty state for the
            table, and a dialog inside it would unmount before it could open the new solution's page. */}
        <CreateSolutionDialog
          launchId={launchId}
          disabled={!canWrite}
          describedBy="launch-solutions-permission"
        />
      </div>
      <p role="status" className="text-sm">
        {moved}
      </p>
      {solutions.isPending && <p role="status">Loading solutions...</p>}
      {solutions.isError && (
        <ErrorAlert>{errorMessage(solutions.error, "load solutions")}</ErrorAlert>
      )}
      {solutions.data && inLaunch.length === 0 && (
        <EmptyState
          icon={<BrandIcon slot="empty" fallback={Layers} />}
          title="No solutions in this launch yet"
          description={
            canWrite
              ? "Create a solution in this launch to start."
              : "Solutions appear here once someone creates one. Contact your administrator to get access."
          }
        />
      )}
      {inLaunch.length > 0 && (
        <Table aria-label="Solutions in this launch">
          <TableHeader>
            <TableRow>
              <TableHead>Name</TableHead>
              <TableHead>Tier</TableHead>
              {/* The Aha! reference comes with the Aha! import (S17b): until then no solution has one. */}
              <TableHead>Aha! reference</TableHead>
              <TableHead>Last updated</TableHead>
              <TableHead>
                <span className="sr-only">Actions</span>
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {inLaunch.map((solution) => (
              <TableRow key={solution.id}>
                <TableCell className="font-medium">
                  <Link
                    to="/solutions/$solutionId"
                    params={{ solutionId: solution.id }}
                    className="text-primary underline underline-offset-4"
                  >
                    {solution.name}
                  </Link>
                </TableCell>
                <TableCell>
                  <TierCell
                    solution={solution}
                    disabled={!canWrite}
                    noPermissionId="launch-solutions-permission"
                  />
                </TableCell>
                <TableCell>(None)</TableCell>
                <TableCell>
                  <time dateTime={solution.updated_at} title={relativeTime(solution.updated_at)}>
                    {formatDateTime(solution.updated_at)}
                  </time>
                </TableCell>
                <TableCell>
                  <Button
                    size="sm"
                    variant="outline"
                    aria-label={`Move to launch for ${solution.name}`}
                    disabled={!canManage}
                    aria-describedby={canManage ? undefined : managePermissionId}
                    onClick={(event) => {
                      opener.current = event.currentTarget;
                      setMoved(null);
                      setMoving(solution);
                    }}
                  >
                    Move to launch
                  </Button>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}

      <MoveSolutionDialog
        solution={moving}
        currentLaunchId={launchId}
        onClose={() => setMoving(null)}
        onMoved={(solution, launchName) => {
          setMoved(`${solution.name} moved to ${launchName}`);
          setMoving(null);
        }}
        onCloseAutoFocus={restoreFocus}
      />
    </div>
  );
}
