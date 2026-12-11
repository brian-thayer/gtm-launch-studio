import { TriangleAlert } from "lucide-react";
import type { NameWarning } from "@/api/types";

/**
 * What the API said about a launch's name, in its own words (the naming pattern and its example come from
 * `config/launch_naming.yaml`, so no name is written here). Each one has an icon and text, never colour alone.
 */
export function NameWarnings({
  warnings,
  className,
}: {
  warnings: NameWarning[];
  className?: string;
}) {
  if (warnings.length === 0) return null;
  return (
    <ul className={className ?? "space-y-1"} aria-label="Name warnings">
      {warnings.map((warning) => (
        <li
          key={`${warning.code}-${warning.launch_id ?? ""}`}
          className="flex items-start gap-2 text-sm"
        >
          <TriangleAlert aria-hidden className="mt-0.5 size-4 shrink-0" />
          {warning.message}
        </li>
      ))}
    </ul>
  );
}
