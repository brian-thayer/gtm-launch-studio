import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";

/** A status as text with an icon, never colour alone. Used by the plan's job column and the launch board. */
export function StatusLabel({
  label,
  icon: Icon,
  className,
}: {
  label: string;
  icon: LucideIcon;
  className?: string;
}) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <Icon aria-hidden className={cn("size-4 shrink-0", className)} />
      {label}
    </span>
  );
}
