import { useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate } from "@tanstack/react-router";
import type { LaunchCreated } from "@/api/types";
import { NameWarnings } from "@/components/launches/NameWarnings";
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
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useCreateLaunch } from "@/hooks/useLaunches";
import { errorMessage } from "@/lib/errors";

/** The button that opens `CreateLaunchDialog`. It must be rendered inside the dialog's `children`. */
export function CreateLaunchButton({
  disabled = false,
  describedBy,
}: {
  disabled?: boolean;
  /** The id of the text that says why the button is disabled. */
  describedBy?: string;
}) {
  return (
    <DialogTrigger asChild>
      <Button disabled={disabled} aria-describedby={disabled ? describedBy : undefined}>
        Create launch
      </Button>
    </DialogTrigger>
  );
}

/**
 * The Create launch dialog, wrapped around the part of the page that holds `CreateLaunchButton`s. A launch is
 * created even when its name doesn't follow the naming pattern: then the dialog stays open on what the API
 * warned about, with a link to the launch. A name with no warnings goes straight to the launch page. The API
 * has no way to check a name before it is created, so the warnings can only be shown after.
 *
 * **Put it above the buttons, at a position that doesn't change** (see `AhaImportDialog`): creating the first
 * launch swaps the empty state for the list, and a dialog that lived inside the empty state would vanish with
 * it, before the warning could be read.
 */
export function CreateLaunchDialog({ children }: { children: ReactNode }) {
  const navigate = useNavigate();
  const create = useCreateLaunch();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [targetDate, setTargetDate] = useState("");
  const [description, setDescription] = useState("");
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [created, setCreated] = useState<LaunchCreated | null>(null);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim()) {
      setFieldError("Name is required");
      return;
    }
    create.mutate(
      { name: name.trim(), description: description.trim(), targetDate },
      {
        onSuccess: (result) => {
          if (result.warnings.length > 0) {
            setCreated(result);
            return;
          }
          setOpen(false);
          void navigate({ to: "/launches/$launchId", params: { launchId: result.launch.id } });
        },
      },
    );
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (!next) {
          setName("");
          setTargetDate("");
          setDescription("");
          setFieldError(null);
          setCreated(null);
          create.reset();
        }
      }}
    >
      {children}
      <DialogContent>
        {created ? (
          <>
            <DialogHeader>
              <DialogTitle>Launch created</DialogTitle>
              <DialogDescription>
                {created.launch.name} is created. Its name has a warning, so a team member may want
                to rename it.
              </DialogDescription>
            </DialogHeader>
            <NameWarnings warnings={created.warnings} />
            <DialogFooter>
              <DialogClose asChild>
                <Button type="button" variant="outline">
                  Close
                </Button>
              </DialogClose>
              <Button asChild autoFocus>
                <Link
                  to="/launches/$launchId"
                  params={{ launchId: created.launch.id }}
                  onClick={() => setOpen(false)}
                >
                  Open launch
                </Link>
              </Button>
            </DialogFooter>
          </>
        ) : (
          <form onSubmit={submit} className="grid gap-4" noValidate>
            <DialogHeader>
              <DialogTitle>Create launch</DialogTitle>
              <DialogDescription>
                A launch holds the solutions a team drafts and reviews together. You become its
                owner.
              </DialogDescription>
            </DialogHeader>
            <div className="space-y-1">
              <FieldLabel htmlFor="launch-name" required>
                Name
              </FieldLabel>
              <Input
                id="launch-name"
                value={name}
                onChange={(event) => {
                  setName(event.target.value);
                  setFieldError(null);
                }}
                required
                aria-invalid={fieldError ? true : undefined}
                aria-describedby={fieldError ? "launch-name-error" : "launch-name-help"}
              />
              {fieldError ? (
                <p id="launch-name-error" className="text-sm text-destructive">
                  {fieldError}
                </p>
              ) : (
                <p id="launch-name-help" className="text-xs text-muted-foreground">
                  Use the name your team gives the launch in Aha!. A name that doesn't follow the
                  naming pattern is still created, with a warning.
                </p>
              )}
            </div>
            <div className="space-y-1">
              <FieldLabel htmlFor="launch-target-date">Target date</FieldLabel>
              <Input
                id="launch-target-date"
                type="date"
                value={targetDate}
                onChange={(event) => setTargetDate(event.target.value)}
              />
            </div>
            <div className="space-y-1">
              <FieldLabel htmlFor="launch-description">Description</FieldLabel>
              <Textarea
                id="launch-description"
                value={description}
                onChange={(event) => setDescription(event.target.value)}
              />
            </div>
            {create.isError && (
              <ErrorAlert>{errorMessage(create.error, "create launch")}</ErrorAlert>
            )}
            <DialogFooter>
              <DialogClose asChild>
                <Button type="button" variant="outline">
                  Cancel
                </Button>
              </DialogClose>
              <Button type="submit" disabled={create.isPending}>
                {create.isPending ? "Creating launch..." : "Create launch"}
              </Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}
