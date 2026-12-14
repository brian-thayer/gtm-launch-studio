import type { LaunchGenerateResult } from "@/api/types";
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
import { useDraftMissing } from "@/hooks/useBoard";
import { errorMessage } from "@/lib/errors";
import { plural } from "@/lib/text";

/** The solutions a launch-wide request left out, each with the API's reason. */
export function SkippedList({
  skipped,
  names,
}: {
  skipped: LaunchGenerateResult["skipped"];
  names: Map<string, string>;
}) {
  if (skipped.length === 0) return null;
  return (
    <div className="space-y-1 text-sm">
      <p className="font-medium">Skipped</p>
      <ul className="list-disc space-y-1 pl-5">
        {skipped.map((item) => (
          <li key={item.solution_id}>
            {names.get(item.solution_id) ?? "A solution"}: {item.reason}
          </li>
        ))}
      </ul>
    </div>
  );
}

/**
 * The confirmation after a dry run: how many drafts the request would queue, for how many solutions. Only
 * "Draft N assets" sends the real request. A count over the per-request limit (`capped`) can't be confirmed:
 * it asks for a smaller selection. Should the real request be refused anyway (the limit is the server's), the
 * API's reason, which names the limit, is shown here. There is no trigger, so the page passes
 * `onCloseAutoFocus` to give focus back to the button that opened it.
 */
export function DraftMissingDialog({
  launchId,
  preview,
  request,
  names,
  onClose,
  onQueued,
  onCloseAutoFocus,
}: {
  launchId: string;
  /** The dry run's answer. The dialog is open while it is set. */
  preview: LaunchGenerateResult | null;
  /** The selection the dry run counted, sent again for the real request. */
  request: { solutionIds?: string[]; assetKeys?: string[] };
  names: Map<string, string>;
  onClose: () => void;
  onQueued: (result: LaunchGenerateResult) => void;
  onCloseAutoFocus: (event: Event) => void;
}) {
  const draft = useDraftMissing(launchId);
  const total = preview?.total ?? 0;
  const solutions = Object.keys(preview?.counts_by_solution ?? {}).length;

  return (
    <Dialog
      open={preview !== null}
      onOpenChange={(open) => {
        if (!open) {
          draft.reset();
          onClose();
        }
      }}
    >
      <DialogContent onCloseAutoFocus={onCloseAutoFocus}>
        <DialogHeader>
          <DialogTitle>
            Draft {plural(total, "asset")} for {plural(solutions, "solution")}?
          </DialogTitle>
          <DialogDescription>
            Each draft is written from its solution&apos;s context. Assets that already have a
            draft, or are being drafted, are left alone.
          </DialogDescription>
        </DialogHeader>
        {preview?.capped && (
          <ErrorAlert>
            {plural(total, "draft")} is more than one request can queue. Select fewer solutions or
            assets, then try again.
          </ErrorAlert>
        )}
        {preview && <SkippedList skipped={preview.skipped} names={names} />}
        {draft.isError && <ErrorAlert>{errorMessage(draft.error, "queue the drafts")}</ErrorAlert>}
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline">Cancel</Button>
          </DialogClose>
          <Button
            disabled={draft.isPending || preview?.capped !== false || total === 0}
            onClick={() => draft.mutate({ ...request, dryRun: false }, { onSuccess: onQueued })}
          >
            {draft.isPending ? "Queuing drafts..." : `Draft ${plural(total, "asset")}`}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
