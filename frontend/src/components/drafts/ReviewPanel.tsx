import { useId, useRef, useState, type FormEvent } from "react";
import type { AssetSummary, ReviewDecision } from "@/api/types";
import { ErrorAlert, FieldLabel, PermissionNote } from "@/components/solutions/shared";
import { Badge } from "@/components/ui/badge";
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
import { Textarea } from "@/components/ui/textarea";
import { useDecide, useReviewHistory } from "@/hooks/useReviews";
import { errorMessage } from "@/lib/errors";
import { DECISION_DONE, DECISION_PAST, REVIEW_STATE, roleNames } from "@/lib/review";
import { formatDateTime } from "@/lib/time";

/** The two decisions that need a comment, so they open a dialog. Approving is one button. */
type CommentedDecision = Exclude<ReviewDecision, "approve">;

const DIALOG: Record<
  CommentedDecision,
  { title: (asset: string) => string; description: string; submit: string; pending: string }
> = {
  request_changes: {
    title: (asset) => `Request changes to ${asset}?`,
    description:
      "Say what needs to change. The comment is shown in the review history, and the next draft is written with it.",
    submit: "Request changes",
    pending: "Requesting changes...",
  },
  reopen: {
    title: (asset) => `Reopen approval of ${asset}?`,
    description:
      "Say why you are reopening this approval. The comment is shown in the review history, and the draft goes back to ready for review.",
    submit: "Reopen approval",
    pending: "Reopening approval...",
  },
};

const ACTION: Record<ReviewDecision, string> = {
  approve: "approve draft",
  request_changes: "request changes",
  reopen: "reopen approval",
};

/**
 * The dialog for a decision that needs a comment. The comment is required, and the send button stays off until
 * there is one (the API refuses a blank comment too). It has no trigger, so the panel gives focus back. The
 * panel owns the mutation (`decide`), so its status line reports the result of this decision too: a successful
 * close leaves that result alone, and cancelling clears only an error.
 */
function CommentDialog({
  decision,
  assetName,
  versionId,
  decide,
  onClose,
  onDecided,
  onCloseAutoFocus,
}: {
  decision: CommentedDecision | null;
  assetName: string;
  versionId: string;
  decide: ReturnType<typeof useDecide>;
  onClose: () => void;
  onDecided: () => void;
  onCloseAutoFocus: (event: Event) => void;
}) {
  const [comment, setComment] = useState("");
  const commentId = useId();
  const copy = DIALOG[decision ?? "request_changes"];

  const close = () => {
    if (decide.isError) decide.reset();
    setComment("");
    onClose();
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!decision || !comment.trim()) return;
    decide.mutate(
      { versionId, decision, comment },
      {
        onSuccess: () => {
          onDecided();
          close();
        },
      },
    );
  };

  return (
    <Dialog open={decision !== null} onOpenChange={(open) => !open && close()}>
      <DialogContent onCloseAutoFocus={onCloseAutoFocus}>
        <form onSubmit={submit} className="grid gap-4" noValidate>
          <DialogHeader>
            <DialogTitle>{copy.title(assetName)}</DialogTitle>
            <DialogDescription>{copy.description}</DialogDescription>
          </DialogHeader>
          <div className="space-y-1">
            <FieldLabel htmlFor={commentId} required>
              Comment
            </FieldLabel>
            <Textarea
              id={commentId}
              value={comment}
              onChange={(event) => setComment(event.target.value)}
              required
              rows={5}
            />
          </div>
          {decide.isError && decision && (
            <ErrorAlert>{errorMessage(decide.error, ACTION[decision])}</ErrorAlert>
          )}
          <DialogFooter>
            <DialogClose asChild>
              <Button type="button" variant="outline">
                Cancel
              </Button>
            </DialogClose>
            <Button type="submit" disabled={decide.isPending || !comment.trim()}>
              {decide.isPending ? copy.pending : copy.submit}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/** Every decision on the asset, in the order the API sent (oldest first), with who, their role and when. */
function ReviewHistory({ solutionId, assetKey }: { solutionId: string; assetKey: string }) {
  const history = useReviewHistory(solutionId, assetKey);
  if (history.isPending) return <p className="text-sm text-muted-foreground">Loading history...</p>;
  if (history.isError)
    return <ErrorAlert>{errorMessage(history.error, "load review history")}</ErrorAlert>;
  if (history.data.length === 0)
    return <p className="text-sm text-muted-foreground">No review decisions yet</p>;
  return (
    <ul aria-label="Review history" className="divide-y rounded-md border text-sm">
      {history.data.map((entry, index) => (
        <li key={index} className="space-y-1 p-3">
          <p className="font-medium">
            {DECISION_PAST[entry.decision]}, version {entry.version}
          </p>
          <p className="text-muted-foreground">
            {entry.reviewer.display_name}
            {entry.reviewer.role_labels.length > 0 && ` (${entry.reviewer.role_labels.join(", ")})`}
            , <time dateTime={entry.at}>{formatDateTime(entry.at)}</time>
          </p>
          {entry.comment && <p className="whitespace-pre-wrap">{entry.comment}</p>}
        </li>
      ))}
    </ul>
  );
}

/**
 * Where the latest draft stands with its reviewers, what the signed-in person can do about it, and the history.
 * The API decides all of it: `review_state` says what is open (approve or ask for changes while the draft is
 * ready for review, reopen once approved, nothing after changes were requested: the next draft starts again)
 * and `can_review` whether this person holds an approver role for the asset. The panel never compares roles. A
 * control that can't be used is disabled and points at the reason, with the roles' labels from
 * `approver_roles`. A new draft being written (`drafting`) disables them too, as the API would answer 409.
 * Mount it with `key={latest version id}`, so a new draft clears the last decision's message.
 */
export function ReviewPanel({
  solutionId,
  asset,
  drafting,
  idPrefix,
}: {
  solutionId: string;
  asset: AssetSummary;
  /** A drafting job for this asset is queued or running. */
  drafting: boolean;
  idPrefix: string;
}) {
  const decide = useDecide();
  const [dialog, setDialog] = useState<CommentedDecision | null>(null);
  const opener = useRef<HTMLButtonElement | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const decided = useRef(false);

  const state = asset.review_state;
  const { label, icon: Icon, iconClass } = REVIEW_STATE[state];
  const noteId = `${idPrefix}-review-note`;
  const roles = roleNames(asset.approver_roles);
  const usable = asset.can_review && !drafting;
  const busy = decide.isPending;

  // Why the controls are off, in the order a person can act on it.
  const reason =
    asset.approver_roles.length === 0
      ? "This asset type is no longer in the catalog, so it can't be reviewed."
      : drafting
        ? "A new draft is being written. Review it when it is ready."
        : asset.can_review
          ? null
          : state === "approved"
            ? `Only ${roles} can reopen this approval.`
            : `Only ${roles} can approve this asset.`;
  const describedBy = reason ? noteId : undefined;
  const open = (decision: CommentedDecision, button: HTMLButtonElement | null) => {
    opener.current = button;
    decided.current = false;
    decide.reset(); // an earlier refusal or message belongs to the earlier action
    setDialog(decision);
  };

  return (
    <section aria-labelledby={`${idPrefix}-review`} className="space-y-3">
      <h4
        id={`${idPrefix}-review`}
        ref={heading}
        tabIndex={-1}
        className="font-medium outline-none"
      >
        Review
      </h4>
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant="outline">
          <Icon aria-hidden className={iconClass} />
          {label}
        </Badge>
        {state === "ready_for_review" && (
          <>
            <Button
              disabled={!usable || busy}
              aria-describedby={describedBy}
              onClick={() => decide.mutate({ versionId: asset.latest.id, decision: "approve" })}
            >
              {busy ? "Approving..." : "Approve draft"}
            </Button>
            <Button
              variant="outline"
              disabled={!usable || busy}
              aria-describedby={describedBy}
              onClick={(event) => open("request_changes", event.currentTarget)}
            >
              Request changes
            </Button>
          </>
        )}
        {state === "approved" && (
          <Button
            variant="outline"
            disabled={!usable || busy}
            aria-describedby={describedBy}
            onClick={(event) => open("reopen", event.currentTarget)}
          >
            Reopen approval
          </Button>
        )}
      </div>
      {state === "changes_requested" && (
        <p className="text-sm text-muted-foreground">
          Waiting for a new draft. Select Regenerate draft to write one with the comment.
        </p>
      )}
      {reason && state !== "changes_requested" && (
        <PermissionNote id={noteId}>{reason}</PermissionNote>
      )}
      <p role="status" className="text-sm">
        {decide.isSuccess ? DECISION_DONE[decide.variables.decision] : ""}
      </p>
      {/* A refusal of the one-click approval. One that came back to the open dialog shows inside it instead. */}
      {decide.isError && dialog === null && (
        <ErrorAlert>{errorMessage(decide.error, ACTION[decide.variables.decision])}</ErrorAlert>
      )}
      <ReviewHistory solutionId={solutionId} assetKey={asset.asset_key} />

      <CommentDialog
        decision={dialog}
        assetName={asset.name}
        versionId={asset.latest.id}
        decide={decide}
        onClose={() => setDialog(null)}
        onDecided={() => {
          decided.current = true;
        }}
        // After a decision the button that opened the dialog is replaced (the state changed), so focus goes to
        // this section's heading. After Cancel it goes back to the button.
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          (decided.current ? heading.current : opener.current)?.focus();
        }}
      />
    </section>
  );
}
