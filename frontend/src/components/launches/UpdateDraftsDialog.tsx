import type { LaunchGenerateResult, Severity } from "@/api/types";
import { SkippedList } from "@/components/launches/DraftMissingDialog";
import { ModelCallNote } from "@/components/llm/ModelCallNote";
import { ErrorAlert } from "@/components/solutions/shared";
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
import { useUpdateDrafts } from "@/hooks/useBoard";
import { useLlmStatus } from "@/hooks/useLlmStatus";
import { errorMessage } from "@/lib/errors";
import { plural } from "@/lib/text";

/** What the dry run counted, sent again for the real request. */
export interface UpdateSelection {
  solutionIds?: string[];
  assetKeys?: string[];
  minSeverity: Severity;
  includeDeferred: boolean;
}

/**
 * The confirmation after a dry run of "Update drafts": how many stale drafts the request would write again, for
 * how many solutions ("Update 7 drafts for 3 solutions?"). Only "Update N drafts" sends the real request, and it
 * is the only thing on the board that starts a draft because facts changed. A count over the per-request limit
 * (`capped`) can't be confirmed: it asks for a smaller selection. Should the real request be refused anyway, the
 * API's reason, which names the limit, is shown here. There is no trigger, so the page passes `onCloseAutoFocus`
 * to give focus back to the button that opened it.
 */
export function UpdateDraftsDialog({
  launchId,
  preview,
  selection,
  names,
  onClose,
  onQueued,
  onCloseAutoFocus,
}: {
  launchId: string;
  /** The dry run's answer. The dialog is open while it is set. */
  preview: LaunchGenerateResult | null;
  selection: UpdateSelection;
  names: Map<string, string>;
  onClose: () => void;
  onQueued: (result: LaunchGenerateResult) => void;
  onCloseAutoFocus: (event: Event) => void;
}) {
  const update = useUpdateDrafts(launchId);
  const real = useLlmStatus().data?.mode === "bedrock";
  const total = preview?.total ?? 0;
  const solutions = Object.keys(preview?.counts_by_solution ?? {}).length;

  return (
    <Dialog
      open={preview !== null}
      onOpenChange={(open) => {
        if (!open) {
          update.reset();
          onClose();
        }
      }}
    >
      <DialogContent onCloseAutoFocus={onCloseAutoFocus}>
        <DialogHeader>
          <DialogTitle>
            Update {plural(total, "draft")} for {plural(solutions, "solution")}?
          </DialogTitle>
          <DialogDescription>
            Each draft is written again from what changed, and its old version stays. A new version
            starts as ready for review, so an approved draft needs approving again.
          </DialogDescription>
        </DialogHeader>
        <ModelCallNote calls={total} />
        {preview?.capped && (
          <ErrorAlert>
            {plural(total, "draft")} is more than one request can queue. The limit is {preview.cap}.
            Select fewer solutions or assets, then try again.
          </ErrorAlert>
        )}
        {preview && <SkippedList skipped={preview.skipped} names={names} />}
        {update.isError && (
          <ErrorAlert>{errorMessage(update.error, "queue the updates")}</ErrorAlert>
        )}
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline">Cancel</Button>
          </DialogClose>
          <Button
            disabled={update.isPending || preview?.capped !== false || total === 0}
            onClick={() => update.mutate({ ...selection, dryRun: false }, { onSuccess: onQueued })}
          >
            {update.isPending
              ? "Queuing updates..."
              : `Update ${plural(total, "draft")}${real ? " with Claude" : ""}`}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
