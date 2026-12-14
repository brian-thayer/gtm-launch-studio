import type { ReactNode } from "react";

/**
 * A native checkbox with its label. `hiddenLabel` is read by a screen reader after the visible text, so the
 * accessible name starts with what is on screen and still tells apart the same checkbox on many rows.
 */
export function Check({
  checked,
  onChange,
  disabled,
  describedBy,
  children,
  hiddenLabel,
}: {
  checked: boolean;
  onChange: (checked: boolean) => void;
  disabled?: boolean;
  describedBy?: string;
  children?: ReactNode;
  hiddenLabel?: string;
}) {
  return (
    <label className="flex items-center gap-2 text-sm">
      <input
        type="checkbox"
        className="size-4 shrink-0 accent-primary"
        checked={checked}
        disabled={disabled}
        aria-describedby={describedBy}
        onChange={(event) => onChange(event.target.checked)}
      />
      <span>
        {children}
        {children && hiddenLabel && " "}
        {hiddenLabel && <span className="sr-only">{hiddenLabel}</span>}
      </span>
    </label>
  );
}
