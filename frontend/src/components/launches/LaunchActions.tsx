import { useState, type FormEvent } from "react";
import { useNavigate } from "@tanstack/react-router";
import type { Launch } from "@/api/types";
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
import { useArchiveLaunch, useRenameLaunch } from "@/hooks/useLaunches";
import { errorMessage } from "@/lib/errors";

function RenameLaunchDialog({
  launch,
  disabled,
  describedBy,
}: {
  launch: Launch;
  disabled: boolean;
  describedBy: string | undefined;
}) {
  const rename = useRenameLaunch(launch.id);
  const [open, setOpen] = useState(false);
  const [name, setName] = useState(launch.name);
  const [fieldError, setFieldError] = useState<string | null>(null);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim()) {
      setFieldError("Name is required");
      return;
    }
    rename.mutate(name.trim(), { onSuccess: () => setOpen(false) });
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        // Every visit starts from the launch's current name.
        setName(launch.name);
        setFieldError(null);
        rename.reset();
      }}
    >
      <DialogTrigger asChild>
        <Button variant="outline" disabled={disabled} aria-describedby={describedBy}>
          Rename launch
        </Button>
      </DialogTrigger>
      <DialogContent>
        <form onSubmit={submit} className="grid gap-4" noValidate>
          <DialogHeader>
            <DialogTitle>Rename launch</DialogTitle>
            <DialogDescription>
              Imports match a launch by its name and its saved Aha! launch names. Its members and
              solutions stay as they are.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-1">
            <FieldLabel htmlFor="rename-launch-name" required>
              Name
            </FieldLabel>
            <Input
              id="rename-launch-name"
              value={name}
              onChange={(event) => {
                setName(event.target.value);
                setFieldError(null);
              }}
              required
              aria-invalid={fieldError ? true : undefined}
              aria-describedby={fieldError ? "rename-launch-error" : undefined}
            />
            {fieldError && (
              <p id="rename-launch-error" className="text-sm text-destructive">
                {fieldError}
              </p>
            )}
          </div>
          {rename.isError && <ErrorAlert>{errorMessage(rename.error, "rename launch")}</ErrorAlert>}
          <DialogFooter>
            <DialogClose asChild>
              <Button type="button" variant="outline">
                Cancel
              </Button>
            </DialogClose>
            <Button type="submit" disabled={rename.isPending}>
              {rename.isPending ? "Renaming launch..." : "Rename launch"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function ArchiveLaunchDialog({
  launch,
  disabled,
  describedBy,
}: {
  launch: Launch;
  disabled: boolean;
  describedBy: string | undefined;
}) {
  const navigate = useNavigate();
  const archive = useArchiveLaunch(launch.id);
  const [open, setOpen] = useState(false);

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (!next) archive.reset();
      }}
    >
      <DialogTrigger asChild>
        <Button variant="outline" disabled={disabled} aria-describedby={describedBy}>
          Archive launch
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Archive launch?</DialogTitle>
          <DialogDescription>
            {launch.name} leaves the dashboard. Its members and solutions stay, and its page still
            opens from a link.
          </DialogDescription>
        </DialogHeader>
        {archive.isError && (
          <ErrorAlert>{errorMessage(archive.error, "archive launch")}</ErrorAlert>
        )}
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline">Cancel</Button>
          </DialogClose>
          <Button
            variant="destructive"
            disabled={archive.isPending}
            onClick={() =>
              archive.mutate(undefined, {
                onSuccess: () => {
                  setOpen(false);
                  void navigate({ to: "/" });
                },
              })
            }
          >
            {archive.isPending ? "Archiving launch..." : "Archive launch"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** Rename and Archive, for the launch's owner or an administrator. Disabled, with the page's note, for anyone else. */
export function LaunchActions({
  launch,
  canManage,
  permissionId,
}: {
  launch: Launch;
  canManage: boolean;
  /** The id of the page's note about who can manage the launch. */
  permissionId: string;
}) {
  const describedBy = canManage ? undefined : permissionId;
  return (
    <>
      <RenameLaunchDialog launch={launch} disabled={!canManage} describedBy={describedBy} />
      <ArchiveLaunchDialog launch={launch} disabled={!canManage} describedBy={describedBy} />
    </>
  );
}
