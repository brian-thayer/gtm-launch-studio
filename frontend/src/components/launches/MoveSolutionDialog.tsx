import { useState } from "react";
import type { Solution } from "@/api/types";
import { ErrorAlert, FieldLabel } from "@/components/solutions/shared";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Select } from "@/components/ui/select";
import { useLaunches, useMoveSolution } from "@/hooks/useLaunches";
import { errorMessage } from "@/lib/errors";

/**
 * Moves a solution from this launch to another launch. It is controlled (`solution` is the
 * one being moved, or null when closed) and has no trigger, so the caller restores focus in
 * `onCloseAutoFocus`. The API decides who may move it: an owner of both launches, or an administrator.
 */
export function MoveSolutionDialog({
  solution,
  currentLaunchId,
  onClose,
  onMoved,
  onCloseAutoFocus,
}: {
  solution: Solution | null;
  currentLaunchId: string;
  onClose: () => void;
  onMoved: (solution: Solution, launchName: string) => void;
  onCloseAutoFocus: (event: Event) => void;
}) {
  const launches = useLaunches();
  const move = useMoveSolution();
  const [choice, setChoice] = useState("");
  const others = (launches.data ?? []).filter((launch) => launch.id !== currentLaunchId);

  return (
    <Dialog
      open={solution !== null}
      onOpenChange={(open) => {
        if (!open) {
          setChoice("");
          move.reset();
          onClose();
        }
      }}
    >
      <DialogContent onCloseAutoFocus={onCloseAutoFocus}>
        <form
          className="grid gap-4"
          onSubmit={(event) => {
            event.preventDefault();
            const target = others.find((launch) => launch.id === choice);
            if (!solution || !target) return;
            move.mutate(
              { solutionId: solution.id, launchId: target.id },
              { onSuccess: () => onMoved(solution, target.name) },
            );
          }}
        >
          <DialogHeader>
            <DialogTitle>Move to launch</DialogTitle>
            <DialogDescription>
              {solution?.name ?? "The solution"} leaves this launch and joins the launch you select.
              Moving needs an owner of both launches, or an administrator.
            </DialogDescription>
          </DialogHeader>
          {others.length === 0 && !launches.isPending ? (
            <p className="text-sm text-muted-foreground">
              There is no other launch to move it to. Create a launch first.
            </p>
          ) : (
            <div className="space-y-1">
              <FieldLabel htmlFor="move-launch" required>
                Select a launch
              </FieldLabel>
              <Select
                id="move-launch"
                value={choice}
                onChange={(event) => setChoice(event.target.value)}
                required
              >
                <option value="">(None)</option>
                {others.map((launch) => (
                  <option key={launch.id} value={launch.id}>
                    {launch.name}
                  </option>
                ))}
              </Select>
            </div>
          )}
          {move.isError && <ErrorAlert>{errorMessage(move.error, "move solution")}</ErrorAlert>}
          <DialogFooter>
            <DialogClose asChild>
              <Button type="button" variant="outline">
                Cancel
              </Button>
            </DialogClose>
            <Button type="submit" disabled={!choice || move.isPending}>
              {move.isPending ? "Moving solution..." : "Move to launch"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
