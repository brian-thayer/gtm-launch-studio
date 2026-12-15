import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { FileUp } from "lucide-react";
import type { LaunchImportRequest, LaunchImportResult, LaunchPreview } from "@/api/types";
import { MatchStep } from "@/components/imports/MatchStep";
import { ResultStep } from "@/components/imports/ResultStep";
import { ReviewStep } from "@/components/imports/ReviewStep";
import { ErrorAlert, FieldLabel, PermissionNote } from "@/components/solutions/shared";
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
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { useLaunchImport, useLaunchImportPreview } from "@/hooks/useAha";
import { useLaunches } from "@/hooks/useLaunches";
import { can, useMe } from "@/hooks/useMe";
import { errorMessage } from "@/lib/errors";
import {
  groupName,
  initialChoice,
  missingColumnsMessage,
  resolveRow,
  targetToApi,
  type GroupChoice,
  type RowChoice,
} from "@/lib/imports";

type Step = "file" | "match" | "review" | "confirm" | "done";

const STEPS: Record<Step, { number: number; title: string; description: string }> = {
  file: {
    number: 1,
    title: "Import from Aha!",
    description: "You match each launch name in the file to a launch before anything is added.",
  },
  match: {
    number: 2,
    title: "Match launches",
    description: "Each launch name goes to a launch, a new launch, or nowhere.",
  },
  review: {
    number: 3,
    title: "Review solutions",
    description:
      "A row that can't be imported says why. A tier is set and a solution moves only when you tick it.",
  },
  confirm: {
    number: 4,
    title: "Ready to import",
    description: "Importing does not start any drafts.",
  },
  done: {
    number: 5,
    title: "What this import changed",
    description: "Each solution opens to the facts that were added, changed or retired.",
  },
};

/** The line under the match table that says why Next is off, which the button points at. */
const MATCH_NOTE_ID = "match-next-note";

const plural = (count: number, noun: string) => `${count} ${noun}${count === 1 ? "" : "s"}`;

/**
 * The five steps: choose a file, match launches, review solutions, import, read what changed. Closing the
 * dialog unmounts it, so every visit starts clean. `launchId` (the launch page) keeps only the file's groups
 * that name that launch.
 */
function WizardFlow({ launchId, onClose }: { launchId?: string; onClose: () => void }) {
  const upload = useLaunchImportPreview();
  const run = useLaunchImport();
  const launches = useLaunches();
  const [step, setStep] = useState<Step>("file");
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<LaunchPreview | null>(null);
  const [choices, setChoices] = useState<Record<string, GroupChoice>>({});
  const [rowChoices, setRowChoices] = useState<Record<number, RowChoice>>({});
  const [result, setResult] = useState<LaunchImportResult | null>(null);

  // Next and Back move focus to the new step's heading, so a screen reader starts reading there.
  const title = useRef<HTMLHeadingElement>(null);
  const first = useRef(true);
  useEffect(() => {
    if (first.current) first.current = false;
    else title.current?.focus();
  }, [step]);

  // The file, its preview and the choices always belong together: they change on success only. A new file that
  // fails clears all of them (the old preview is another file's, and its blob would import). A sheet that fails
  // to load keeps the file and the sheet that are still shown, so the select, the counts and Next agree.
  const load = (next: File, sheet?: string) => {
    run.reset();
    upload.mutate(
      { file: next, sheet, launchId },
      {
        onSuccess: (data) => {
          setFile(next);
          setPreview(data);
          setChoices(
            Object.fromEntries(
              data.groups.map((group) => [group.normalized, initialChoice(group)]),
            ),
          );
          setRowChoices({});
        },
        onError: () => {
          if (sheet !== undefined) return;
          setFile(null);
          setPreview(null);
          setChoices({});
          setRowChoices({});
        },
      },
    );
  };
  const pick = (files?: FileList | null) => {
    const chosen = files?.[0];
    if (chosen) load(chosen);
  };

  const groups = preview?.groups ?? [];
  const rows = preview?.rows ?? [];
  const groupOf = (key: string) => groups.find((group) => group.normalized === key);

  const resolved = rows.flatMap((row) => {
    const group = groupOf(row.group);
    const choice = choices[row.group];
    return group && choice
      ? [{ row, ...resolveRow(row, group, choice.target, rowChoices[row.index]) }]
      : [];
  });
  const importing = resolved.filter((entry) => entry.imports);
  const unconfirmed = resolved.filter((entry) => entry.moves && !entry.confirmMove).length;
  const tiers = importing.filter((entry) => entry.applyTier).length;
  // The API's own count, from the preview: facts the file no longer carries are retired by the import.
  const retired = importing.reduce((sum, entry) => sum + entry.row.facts.retired, 0);
  const everySkipped = groups.every((group) => choices[group.normalized]?.target.kind === "skip");
  // A near match has no default: the person decides before the review (ADR-0011).
  const undecided = groups.filter((group) => choices[group.normalized]?.pending);

  const submit = () => {
    if (!preview) return;
    const body: LaunchImportRequest = {
      blob_key: preview.blob_key,
      sheet: preview.sheet,
      groups: groups.map((group) => {
        const choice = choices[group.normalized]!;
        return {
          aha_value: group.aha_value,
          target: targetToApi(choice.target),
          save_alias: choice.saveAlias && choice.target.kind === "launch",
        };
      }),
      rows: resolved.map(({ row, include, applyTier, confirmMove }) => ({
        index: row.index,
        include,
        apply_tier: applyTier,
        confirm_move: confirmMove,
      })),
      include_ignored: [],
      exclude: [],
    };
    run.mutate(body, {
      onSuccess: (answer) => {
        setResult(answer);
        setStep("done");
      },
    });
  };

  const problem = upload.isError
    ? (missingColumnsMessage(upload.error) ??
      errorMessage(upload.error, preview ? "load sheet" : "upload file"))
    : null;
  const launchName = launches.data?.find((launch) => launch.id === launchId)?.name;
  const here = STEPS[step];

  const body: ReactNode = (() => {
    switch (step) {
      case "file":
        return (
          <>
            <div
              onDragOver={(event) => event.preventDefault()}
              onDrop={(event) => {
                event.preventDefault();
                // The file input is disabled while a file is read; a drop must not start a second read.
                if (!upload.isPending) pick(event.dataTransfer.files);
              }}
              className="grid justify-items-center gap-2 rounded-lg border border-dashed p-6 text-center"
            >
              <FileUp aria-hidden className="size-6 text-muted-foreground" />
              <FieldLabel htmlFor="import-file">
                Drag and drop or select an Aha! export (.csv, .xlsx)
              </FieldLabel>
              <Input
                id="import-file"
                type="file"
                accept=".csv,.xlsx"
                disabled={upload.isPending}
                onChange={(event) => pick(event.target.files)}
              />
            </div>
            {upload.isPending && <p role="status">Reading file...</p>}
            {problem && <ErrorAlert>{problem}</ErrorAlert>}
            {preview && file && (
              <div className="space-y-2 text-sm">
                <p role="status">
                  {file.name}: {plural(preview.groups.length, "launch name")},{" "}
                  {plural(preview.total_rows, "row")}
                </p>
                {preview.sheets.length > 1 && (
                  <div className="max-w-xs space-y-1">
                    <FieldLabel htmlFor="import-sheet">Select a sheet</FieldLabel>
                    <Select
                      id="import-sheet"
                      value={preview.sheet}
                      disabled={upload.isPending}
                      onChange={(event) => load(file, event.target.value)}
                    >
                      {preview.sheets.map((sheet) => (
                        <option key={sheet.name} value={sheet.name}>
                          {sheet.name}
                        </option>
                      ))}
                    </Select>
                  </div>
                )}
                {preview.groups.length === 0 && (
                  <p>
                    {launchId
                      ? `No rows in this file name ${launchName ?? "this launch"}. Select another file, or import from Home to match the file's launch names to launches.`
                      : "This sheet has no rows to import. Select another sheet or file."}
                  </p>
                )}
              </div>
            )}
          </>
        );
      case "match":
        return (
          <>
            <MatchStep
              groups={groups}
              choices={choices}
              onChange={(key, choice) => setChoices((current) => ({ ...current, [key]: choice }))}
            />
            {undecided.length > 0 ? (
              <p id={MATCH_NOTE_ID} role="status" className="text-sm text-muted-foreground">
                Choose a launch, create one or skip for {undecided.map(groupName).join(", ")}. It is
                spelled differently from a launch that exists.
              </p>
            ) : (
              everySkipped && (
                <p id={MATCH_NOTE_ID} className="text-sm text-muted-foreground">
                  Every group is set to skip. Select a launch for at least one group.
                </p>
              )
            )}
          </>
        );
      case "review":
        return (
          <ReviewStep
            groups={groups}
            rows={rows}
            choices={choices}
            rowChoices={rowChoices}
            onRow={(index, patch) =>
              setRowChoices((current) => ({ ...current, [index]: { ...current[index], ...patch } }))
            }
          />
        );
      case "confirm":
        return (
          <div className="space-y-3 text-sm">
            <ul aria-label="What will be imported" className="list-disc space-y-1 pl-5">
              {groups.flatMap((group) => {
                const { target, saveAlias } = choices[group.normalized]!;
                const count = importing.filter(
                  (entry) => entry.row.group === group.normalized,
                ).length;
                if (target.kind === "skip" || count === 0) return [];
                const where =
                  target.kind === "create"
                    ? `a new launch, ${target.name}`
                    : (launches.data?.find((launch) => launch.id === target.launchId)?.name ??
                      "the launch");
                return [
                  <li key={group.normalized}>
                    {plural(count, "solution")} into {where}
                    {saveAlias &&
                      target.kind === "launch" &&
                      `, saving ${group.aha_value.trim()} as a launch name`}
                  </li>,
                ];
              })}
              {tiers > 0 && <li>{plural(tiers, "tier")} set from the file</li>}
            </ul>
            {retired > 0 && (
              <p>
                {plural(retired, "fact")} the file no longer carries {retired === 1 ? "is" : "are"}{" "}
                retired. Their history stays.
              </p>
            )}
            {unconfirmed > 0 && (
              <p>
                {plural(unconfirmed, "row")} would move a solution to another launch and{" "}
                {unconfirmed === 1 ? "is" : "are"} not ticked to move. The import skips{" "}
                {unconfirmed === 1 ? "it" : "them"}.
              </p>
            )}
            {run.isError && <ErrorAlert>{errorMessage(run.error, "import solutions")}</ErrorAlert>}
          </div>
        );
      case "done":
        return (
          result && <ResultStep result={result} rows={rows} choices={choices} onClose={onClose} />
        );
    }
  })();

  const back: Record<Step, Step | null> = {
    file: null,
    match: "file",
    review: "match",
    confirm: "review",
    done: null,
  };
  const forward: Partial<Record<Step, Step>> = {
    file: "match",
    match: "review",
    review: "confirm",
  };
  const canAdvance =
    step === "file"
      ? preview !== null && preview.groups.length > 0 && !upload.isPending
      : step === "match"
        ? !everySkipped && undecided.length === 0
        : true;

  return (
    <>
      <DialogHeader>
        <p className="text-xs text-muted-foreground">Step {here.number} of 5</p>
        <DialogTitle ref={title} tabIndex={-1} className="outline-none">
          {here.title}
        </DialogTitle>
        <DialogDescription>{here.description}</DialogDescription>
      </DialogHeader>
      {body}
      <DialogFooter>
        {step === "done" ? (
          <DialogClose asChild>
            <Button>Close</Button>
          </DialogClose>
        ) : (
          <>
            <DialogClose asChild>
              <Button variant="outline">Cancel</Button>
            </DialogClose>
            {back[step] && (
              <Button
                variant="outline"
                disabled={run.isPending}
                onClick={() => {
                  // A failed import's error belongs to the choices it was sent with, so it goes when they can change.
                  run.reset();
                  setStep(back[step]!);
                }}
              >
                Back
              </Button>
            )}
            {step === "confirm" ? (
              <Button disabled={run.isPending || importing.length === 0} onClick={submit}>
                {run.isPending ? "Importing..." : `Import ${plural(importing.length, "solution")}`}
              </Button>
            ) : (
              <Button
                disabled={!canAdvance}
                aria-describedby={
                  step === "match" && (undecided.length > 0 || everySkipped)
                    ? MATCH_NOTE_ID
                    : undefined
                }
                onClick={() => setStep(forward[step]!)}
              >
                Next
              </Button>
            )}
          </>
        )}
      </DialogFooter>
    </>
  );
}

const NO_IMPORT_PERMISSION =
  "You can add context but not import from Aha!. Contact your administrator to get access.";

const OpenWizard = createContext<((opener: HTMLElement) => void) | null>(null);

/**
 * The dialog behind every launch Import from Aha! button. Put it **above** the buttons that open it, at a
 * position that doesn't change: importing the first launch swaps a page's empty state for its list, and a
 * dialog inside the empty state would vanish before the result could be read. `launchId` is the launch page's
 * launch.
 *
 * It is **not** a Radix `Dialog` around its children. A `DialogTrigger` opens the nearest root, and the
 * dashboard already has the Create launch dialog around the same buttons, so a nested root would take that
 * dialog's trigger too. The wizard is a controlled sibling that the button opens through a context, and it
 * gives focus back to that button itself.
 */
export function ImportWizard({
  launchId,
  children,
}: {
  launchId?: string;
  /** The page, with an `ImportWizardButton` somewhere inside it. */
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const opener = useRef<HTMLElement | null>(null);
  return (
    <OpenWizard.Provider
      value={(button) => {
        opener.current = button;
        setOpen(true);
      }}
    >
      {children}
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent
          className="max-h-[calc(100%-2rem)] overflow-y-auto sm:max-w-5xl"
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            opener.current?.focus();
          }}
        >
          <WizardFlow launchId={launchId} onClose={() => setOpen(false)} />
        </DialogContent>
      </Dialog>
    </OpenWizard.Provider>
  );
}

/**
 * Opens the surrounding `ImportWizard`; focus returns here when it closes. Importing needs `import:run` and
 * `context:write`. The button is disabled without them and points at `describedBy` (the page's note for a
 * missing `context:write`) or at its own note.
 */
export function ImportWizardButton({ describedBy }: { describedBy?: string }) {
  const { data: me } = useMe();
  const open = useContext(OpenWizard);
  const canWrite = can(me, "context:write");
  const canImport = can(me, "import:run");
  const disabled = !open || !canWrite || !canImport;

  return (
    <>
      <Button
        variant="outline"
        disabled={disabled}
        aria-describedby={
          disabled ? (canWrite ? "launch-import-permission" : describedBy) : undefined
        }
        onClick={(event) => open?.(event.currentTarget)}
      >
        <FileUp aria-hidden />
        Import from Aha!
      </Button>
      {canWrite && !canImport && (
        <PermissionNote id="launch-import-permission">{NO_IMPORT_PERMISSION}</PermissionNote>
      )}
    </>
  );
}
