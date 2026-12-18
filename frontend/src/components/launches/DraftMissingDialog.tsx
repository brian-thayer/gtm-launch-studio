import { AlertTriangle } from "lucide-react";

import type { LaunchGenerateResult } from "@/api/types";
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
import { useDraftMissing } from "@/hooks/useBoard";
import { useLlmStatus } from "@/hooks/useLlmStatus";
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
 * What to do after a batch of a big launch is queued: the advice, not a gate. The API says whether it applies
 * (`review_first`: the whole launch is over its threshold); nothing here or on the server holds the next request
 * back, and no number is worked out in the UI.
 */
export const REVIEW_BEFORE_NEXT =
  "When these drafts are ready, review them before you ask for the next batch. The app never drafts the next batch for you.";

function ReviewAdvice({ total, launchMissing }: { total: number; launchMissing: number }) {
  const advice = `This launch has ${plural(launchMissing, "asset")} still to draft. Draft this batch of ${total}, review the drafts, then draft the next batch. The app never drafts the next batch for you.`;
  return (
    <div
      role="note"
      className="flex items-start gap-2 rounded-md border border-warning bg-warning/15 p-3 text-sm"
    >
      <AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0" />
      <p>{advice}</p>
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
  const real = useLlmStatus().data?.mode === "bedrock";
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
        <ModelCallNote calls={total} />
        {preview?.capped && (
          <ErrorAlert>
            {plural(total, "draft")} is more than one request can queue. The limit is {preview.cap}.
            Select fewer solutions or assets, then try again.
            {preview.review_first &&
              ` This launch has ${plural(preview.launch_missing, "asset")} still to draft: draft it in batches, and review each batch before you ask for the next.`}
          </ErrorAlert>
        )}
        {preview?.review_first && !preview.capped && (
          <ReviewAdvice total={total} launchMissing={preview.launch_missing} />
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
            {draft.isPending
              ? "Queuing drafts..."
              : `Draft ${plural(total, "asset")}${real ? " with Claude" : ""}`}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
