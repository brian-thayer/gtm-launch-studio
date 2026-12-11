import { useState, type FormEvent } from "react";
import { useNavigate } from "@tanstack/react-router";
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
import { useCreateSolution } from "@/hooks/useSolutions";
import { errorMessage } from "@/lib/errors";

/**
 * The Create solution button and its dialog. A new solution opens on its own page, ready for context. With a
 * `launchId` the solution is created inside that launch.
 */
export function CreateSolutionDialog({
  disabled = false,
  describedBy,
  launchId,
}: {
  disabled?: boolean;
  /** The id of the text that says why the button is disabled. */
  describedBy?: string;
  launchId?: string;
}) {
  const navigate = useNavigate();
  const create = useCreateSolution(launchId);
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [fieldError, setFieldError] = useState<string | null>(null);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim()) {
      setFieldError("Name is required");
      return;
    }
    create.mutate(name.trim(), {
      onSuccess: (solution) => {
        setOpen(false);
        void navigate({ to: "/solutions/$solutionId", params: { solutionId: solution.id } });
      },
    });
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (!next) {
          setName("");
          setFieldError(null);
          create.reset();
        }
      }}
    >
      <DialogTrigger asChild>
        <Button disabled={disabled} aria-describedby={disabled ? describedBy : undefined}>
          Create solution
        </Button>
      </DialogTrigger>
      <DialogContent>
        <form onSubmit={submit} className="grid gap-4" noValidate>
          <DialogHeader>
            <DialogTitle>Create solution</DialogTitle>
            <DialogDescription>
              {launchId
                ? "Give the solution a name. It is created in this launch, and you add its context on the next page."
                : "Give the solution a name. You add its context on the next page."}
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-1">
            <FieldLabel htmlFor="solution-name" required>
              Name
            </FieldLabel>
            <Input
              id="solution-name"
              value={name}
              onChange={(event) => {
                setName(event.target.value);
                setFieldError(null);
              }}
              required
              aria-invalid={fieldError ? true : undefined}
              aria-describedby={fieldError ? "solution-name-error" : undefined}
            />
            {fieldError && (
              <p id="solution-name-error" className="text-sm text-destructive">
                {fieldError}
              </p>
            )}
          </div>
          {create.isError && (
            <ErrorAlert>{errorMessage(create.error, "create solution")}</ErrorAlert>
          )}
          <DialogFooter>
            <DialogClose asChild>
              <Button type="button" variant="outline">
                Cancel
              </Button>
            </DialogClose>
            <Button type="submit" disabled={create.isPending}>
              {create.isPending ? "Creating solution..." : "Create solution"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
