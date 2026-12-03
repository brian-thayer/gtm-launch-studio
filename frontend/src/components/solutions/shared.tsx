import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

/** The asterisk after a required field's label. The input itself carries `required`, so it is hidden from screen readers. */
export function RequiredMark() {
  return <span aria-hidden>*</span>;
}

export function FieldLabel({
  htmlFor,
  required = false,
  children,
}: {
  htmlFor: string;
  required?: boolean;
  children: ReactNode;
}) {
  return (
    <label htmlFor={htmlFor} className="text-sm font-medium">
      {children}
      {required && <RequiredMark />}
    </label>
  );
}

/** An action's error. The API's own sentence is shown when it has one; see `errorMessage`. */
export function ErrorAlert({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <p role="alert" className={cn("text-sm text-destructive", className)}>
      {children}
    </p>
  );
}

/** Why a control is disabled. Point the control at it with `aria-describedby={id}`. */
export function PermissionNote({ id, children }: { id: string; children: ReactNode }) {
  return (
    <p id={id} className="rounded-md border border-dashed p-3 text-sm text-muted-foreground">
      {children}
    </p>
  );
}

export const NO_WRITE_PERMISSION =
  "You can read this solution but not change it. Contact your administrator to get access.";
