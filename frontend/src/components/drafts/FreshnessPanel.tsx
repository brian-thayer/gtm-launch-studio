import { useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Minus, Pencil, RefreshCw, type LucideIcon } from "lucide-react";
import type {
  AssetSummary,
  Freshness,
  FreshnessAction,
  FreshnessChange,
  Solution,
} from "@/api/types";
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
import { useTiers } from "@/hooks/useCatalog";
import { useDefer, useFreshness, useKeepCurrent } from "@/hooks/useFreshness";
import { useLaunchImports } from "@/hooks/useImports";
import { can, useMe } from "@/hooks/useMe";
import { errorMessage } from "@/lib/errors";
import { SEVERITY_LABEL } from "@/lib/freshness";
import { percentChanged } from "@/lib/imports";
import { roleNames } from "@/lib/review";
import { formatDateTime } from "@/lib/time";
import { cn } from "@/lib/utils";

const NO_GENERATE_PERMISSION =
  "You can read this draft but not defer or update it. Contact your administrator to get access.";

// Each kind of change is a word and an icon, never a colour alone.
const KIND: Record<FreshnessChange["kind"], { label: string; icon: LucideIcon }> = {
  changed: { label: "Changed", icon: Pencil },
  removed: { label: "Removed", icon: Minus },
};

type Reasoned = ReturnType<typeof useKeepCurrent> | ReturnType<typeof useDefer>;

/**
 * The dialog for an action that takes a reason: keep (the reason is required, and the button stays off while it
 * is blank, as the API refuses a blank one too) and defer (optional). It has no trigger, so the panel gives
 * focus back. The panel owns the mutation, so a failure is shown here and a success closes the dialog.
 */
function ReasonDialog({
  open,
  title,
  description,
  submit,
  pending,
  required,
  versionId,
  action,
  failedAction,
  onClose,
  onDone,
  onCloseAutoFocus,
}: {
  open: boolean;
  title: string;
  description: string;
  submit: string;
  pending: string;
  required: boolean;
  versionId: string;
  action: Reasoned;
  /** The action in a phrase for the error: "keep draft". */
  failedAction: string;
  onClose: () => void;
  onDone: () => void;
  onCloseAutoFocus: (event: Event) => void;
}) {
  const [reason, setReason] = useState("");
  const reasonId = useId();

  const close = () => {
    if (action.isError) action.reset();
    setReason("");
    onClose();
  };
  const send = (event: FormEvent) => {
    event.preventDefault();
    if (required && !reason.trim()) return;
    action.mutate(
      { versionId, reason },
      {
        onSuccess: () => {
          onDone();
          close();
        },
      },
    );
  };

  return (
    <Dialog open={open} onOpenChange={(next) => !next && close()}>
      <DialogContent onCloseAutoFocus={onCloseAutoFocus}>
        <form onSubmit={send} className="grid gap-4" noValidate>
          <DialogHeader>
            <DialogTitle>{title}</DialogTitle>
            <DialogDescription>{description}</DialogDescription>
          </DialogHeader>
          <div className="space-y-1">
            <FieldLabel htmlFor={reasonId} required={required}>
              {required ? "Reason" : "Reason (optional)"}
            </FieldLabel>
            <Textarea
              id={reasonId}
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              required={required}
              rows={4}
            />
          </div>
          {action.isError && <ErrorAlert>{errorMessage(action.error, failedAction)}</ErrorAlert>}
          <DialogFooter>
            <DialogClose asChild>
              <Button type="button" variant="outline">
                Cancel
              </Button>
            </DialogClose>
            <Button type="submit" disabled={action.isPending || (required && !reason.trim())}>
              {action.isPending ? pending : submit}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/** Where a change came from: "Priya, through an Aha! import (file.xlsx), 12 Feb 2026, 14:30". */
function Provenance({
  verb,
  by,
  importId,
  at,
  launchId,
}: {
  verb: string;
  by: { display_name: string } | null;
  importId: string | null;
  at: string | null;
  launchId: string | null;
}) {
  return (
    <p className="text-xs text-muted-foreground">
      {verb}
      {by ? ` by ${by.display_name}` : ""}
      {importId && (
        <>
          {" through "}
          <ImportName launchId={launchId} importId={importId} />
        </>
      )}
      {at && (
        <>
          {", "}
          <time dateTime={at}>{formatDateTime(at)}</time>
        </>
      )}
    </p>
  );
}

/**
 * "an Aha! import (file.xlsx)": the import's file name when the launch's history has it, and only "an Aha!
 * import" when the solution is in no launch or the import is not in that launch's history (it moved).
 */
function ImportName({ launchId, importId }: { launchId: string | null; importId: string }) {
  const imports = useLaunchImports(launchId ?? "", { enabled: launchId !== null });
  const record = imports.data?.find((item) => item.id === importId);
  return <>an Aha! import{record ? ` (${record.filename})` : ""}</>;
}

function ValueLine({ caption, text }: { caption: string; text: string | null }) {
  return (
    <>
      <dt className="text-muted-foreground">{caption}</dt>
      <dd className="line-clamp-4 break-words whitespace-pre-wrap">{text || "(None)"}</dd>
    </>
  );
}

function ChangeList({
  changes,
  launchId,
}: {
  changes: FreshnessChange[];
  launchId: string | null;
}) {
  return (
    <ul aria-label="Facts that changed" className="space-y-2">
      {changes.map((change) => {
        const { label, icon: Icon } = KIND[change.kind];
        return (
          <li key={`${change.kind}:${change.keypath}`} className="space-y-1 rounded-md border p-2">
            <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
              <Badge variant="outline">
                <Icon aria-hidden />
                {label}
              </Badge>
              {change.label}
              {change.kind === "changed" && (
                <span className="text-xs font-normal text-muted-foreground">
                  {percentChanged(change.change_ratio)}
                </span>
              )}
            </p>
            <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
              <ValueLine
                caption={change.kind === "changed" ? "Old value" : "Value when drafted"}
                text={change.old}
              />
              {change.kind === "changed" && <ValueLine caption="New value" text={change.new} />}
            </dl>
            <Provenance
              verb={change.kind === "changed" ? "Changed" : "Removed"}
              by={change.changed_by}
              importId={change.import_id}
              at={change.at}
              launchId={launchId}
            />
          </li>
        );
      })}
    </ul>
  );
}

const ACTION_WORD: Record<FreshnessAction["kind"], string> = {
  keep: "Kept as it is",
  defer: "Update deferred",
};

/** Every keep and deferral, oldest first as the API sent them, with who, when and why. */
function History({ history }: { history: FreshnessAction[] }) {
  if (history.length === 0) {
    return <p className="text-sm text-muted-foreground">No keeps or deferrals yet</p>;
  }
  return (
    <ul aria-label="Keeps and deferrals" className="divide-y rounded-md border text-sm">
      {history.map((entry, index) => (
        <li key={index} className="space-y-1 p-3">
          <p className="font-medium">{ACTION_WORD[entry.kind]}</p>
          <p className="text-muted-foreground">
            {entry.by.display_name}, <time dateTime={entry.at}>{formatDateTime(entry.at)}</time>
          </p>
          {entry.reason && <p className="whitespace-pre-wrap">{entry.reason}</p>}
        </li>
      ))}
    </ul>
  );
}

/** The measured freshness, as text: severity and counts as the API sent them. */
function StatusLine({ freshness }: { freshness: Freshness }) {
  if (!freshness.stale) {
    return (
      <p className="text-sm">
        <strong>Up to date.</strong> Nothing this draft cites has changed.
      </p>
    );
  }
  const severity = freshness.severity ? ` · ${SEVERITY_LABEL[freshness.severity]}` : "";
  return (
    <p className="text-sm">
      <strong>
        Needs update{severity}
        {freshness.deferred ? ". Update deferred" : ""}
      </strong>
      . Cited facts changed or removed: {freshness.changed_count} of {freshness.cited_total}.
    </p>
  );
}

/**
 * "What changed since this draft": the facts it cites that changed or went (old to new, how much, who, through
 * which import, when), the new facts its asset asks for and a tier change, from `GET .../freshness`, and the
 * three things a person can do about a stale draft: keep it as it is (the asset's approver role, with a
 * reason), defer the update (anyone who can generate, with an optional reason) or write a new version
 * (`onUpdate`, the viewer's regenerate). The API decides all of it, including who may keep (`can_keep`); the
 * panel compares no role and ranks no severity. A control that can't be used is disabled and points at why.
 * None of the three is automatic, and a keep or a deferral starts no draft (invariant 2). Mount it with
 * `key={latest version id}`, so a new draft clears the last action's message.
 */
export function FreshnessPanel({
  solution,
  asset,
  drafting,
  updating,
  onUpdate,
  idPrefix,
}: {
  solution: Solution;
  asset: AssetSummary;
  /** A drafting job for this asset is queued or running. */
  drafting: boolean;
  /** The viewer's update request is on its way. */
  updating: boolean;
  onUpdate: () => void;
  idPrefix: string;
}) {
  const { data: me } = useMe();
  const { tierLabel } = useTiers();
  const freshness = useFreshness(asset.latest.id);
  const keep = useKeepCurrent();
  const defer = useDefer();
  const [dialog, setDialog] = useState<"keep" | "defer" | null>(null);
  const [done, setDone] = useState<"keep" | "defer" | null>(null);
  const opener = useRef<HTMLButtonElement | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const acted = useRef(false);
  const canGenerate = can(me, "asset:generate");
  const keepNoteId = `${idPrefix}-keep-note`;
  const generateNoteId = `${idPrefix}-update-note`;

  const open = (which: "keep" | "defer", button: HTMLButtonElement | null) => {
    opener.current = button;
    acted.current = false;
    keep.reset();
    defer.reset();
    setDialog(which);
  };
  const finish = (which: "keep" | "defer") => {
    acted.current = true;
    setDone(which);
  };

  // After an action the button that opened the dialog may be gone (a kept draft is up to date), so focus goes
  // to this section's heading. After Cancel it goes back to the button.
  const onCloseAutoFocus = (event: Event) => {
    event.preventDefault();
    (acted.current ? heading.current : opener.current)?.focus();
  };

  let body: ReactNode;
  if (freshness.isPending) {
    body = <p role="status">Loading what changed...</p>;
  } else if (freshness.isError) {
    body = <ErrorAlert>{errorMessage(freshness.error, "load what changed")}</ErrorAlert>;
  } else {
    const data = freshness.data;
    const stale = data.stale;
    const roles = roleNames(asset.approver_roles);
    // Why Keep is off, in the order a person can act on it. `can_keep` ignores a job in flight.
    const keepReason =
      asset.approver_roles.length === 0
        ? "This asset type is no longer in the catalog, so this draft can't be kept."
        : drafting
          ? "A new draft is being written."
          : data.can_keep
            ? null
            : `Only ${roles} can keep this draft as it is.`;
    const generateReason = drafting
      ? "A new draft is being written."
      : canGenerate
        ? null
        : NO_GENERATE_PERMISSION;
    // While a draft is being written both reasons are the same sentence: one note serves all three buttons.
    const generateNote = generateReason
      ? generateReason === keepReason
        ? keepNoteId
        : generateNoteId
      : undefined;
    const tierNow = solution.tier_key ? tierLabel(solution.tier_key) : "none";
    const tierThen = asset.latest.tier_key ? tierLabel(asset.latest.tier_key) : "none";

    body = (
      <>
        <StatusLine freshness={data} />
        {stale && data.changed.length + data.removed.length > 0 && (
          <ChangeList changes={[...data.changed, ...data.removed]} launchId={solution.launch_id} />
        )}
        {stale && data.added_required.length > 0 && (
          <ul aria-label="New facts this asset asks for" className="space-y-2">
            {data.added_required.map((fact) => (
              <li key={fact.keypath} className="space-y-1 rounded-md border p-2 text-sm">
                <p className="font-medium">
                  {fact.label}
                  <span className="font-normal text-muted-foreground">
                    {" "}
                    is new, and this asset type asks for it
                  </span>
                </p>
                <Provenance
                  verb="Added"
                  by={fact.added_by}
                  importId={fact.import_id}
                  at={fact.at}
                  launchId={solution.launch_id}
                />
              </li>
            ))}
          </ul>
        )}
        {stale && data.tier_changed && (
          <p className="rounded-md border p-2 text-sm">
            The tier changed. This draft was written for {tierThen}, and the solution is now at{" "}
            {tierNow}.
          </p>
        )}

        {stale && (
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="outline"
                disabled={keepReason !== null || keep.isPending}
                aria-describedby={keepReason ? keepNoteId : undefined}
                onClick={(event) => open("keep", event.currentTarget)}
              >
                Keep current draft
              </Button>
              <Button
                variant="outline"
                disabled={generateReason !== null || data.deferred || defer.isPending}
                aria-describedby={generateNote}
                onClick={(event) => open("defer", event.currentTarget)}
              >
                Defer update
              </Button>
              <Button
                disabled={generateReason !== null || updating}
                aria-describedby={generateNote}
                onClick={onUpdate}
              >
                <RefreshCw aria-hidden />
                {updating || drafting ? "Updating draft..." : "Update draft"}
              </Button>
            </div>
            {keepReason && <PermissionNote id={keepNoteId}>{keepReason}</PermissionNote>}
            {generateReason && generateReason !== keepReason && (
              <PermissionNote id={generateNoteId}>{generateReason}</PermissionNote>
            )}
            <p className="text-sm text-muted-foreground">
              Update draft writes a new version from what changed and keeps this one. A new version
              starts as ready for review, even if this one is approved.
            </p>
          </div>
        )}

        <p role="status" className="text-sm">
          {done === "keep" ? "Draft kept as it is" : done === "defer" ? "Update deferred" : ""}
        </p>

        <div className="space-y-2">
          <h5 className="text-sm font-medium">History of keeps and deferrals</h5>
          <History history={data.history} />
        </div>

        <ReasonDialog
          open={dialog === "keep"}
          title={`Keep ${asset.name} as it is?`}
          description="Say why this draft is still right. The facts and tier as they are now become what it is measured against, and any approval stays. The reason is shown in the history."
          submit="Keep current draft"
          pending="Keeping draft..."
          required
          versionId={asset.latest.id}
          action={keep}
          failedAction="keep draft"
          onClose={() => setDialog(null)}
          onDone={() => finish("keep")}
          onCloseAutoFocus={onCloseAutoFocus}
        />
        <ReasonDialog
          open={dialog === "defer"}
          title={`Defer the update to ${asset.name}?`}
          description="Wait on this update. The draft stays as it is, and the update is left out of a launch-wide update until another change arrives."
          submit="Defer update"
          pending="Deferring update..."
          required={false}
          versionId={asset.latest.id}
          action={defer}
          failedAction="defer update"
          onClose={() => setDialog(null)}
          onDone={() => finish("defer")}
          onCloseAutoFocus={onCloseAutoFocus}
        />
      </>
    );
  }

  const stale = freshness.data?.stale === true;
  return (
    <section
      aria-labelledby={`${idPrefix}-freshness`}
      className={cn("space-y-3", stale && "rounded-md border border-warning bg-warning/10 p-4")}
    >
      <h4
        id={`${idPrefix}-freshness`}
        ref={heading}
        tabIndex={-1}
        className="font-medium outline-none"
      >
        What changed since this draft
      </h4>
      {body}
    </section>
  );
}
