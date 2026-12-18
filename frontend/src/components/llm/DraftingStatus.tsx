import {
  AlertTriangle,
  CircleDollarSign,
  FlaskConical,
  PauseCircle,
  type LucideIcon,
} from "lucide-react";
import type { LlmStatus } from "@/api/types";
import { useLlmStatus } from "@/hooks/useLlmStatus";
import { statusLine } from "@/lib/llm";
import { cn } from "@/lib/utils";

const LOOK: Record<LlmStatus["mode"], { icon: LucideIcon; className: string }> = {
  mock: { icon: FlaskConical, className: "border-border bg-muted/50 text-muted-foreground" },
  bedrock: { icon: CircleDollarSign, className: "border-warning bg-warning/15 text-foreground" },
  none: { icon: PauseCircle, className: "border-border bg-muted/50 text-foreground" },
  mixed: { icon: AlertTriangle, className: "border-warning bg-warning/15 text-foreground" },
};

/**
 * Always visible in the shell: what drafts are written by right now. An icon and words, never colour alone.
 * A polite live region, but not `role="status"`: a page has one status line of its own, and this one belongs to
 * the shell. The mode is the worker's own report (`GET /api/llm/status`), read every 15 seconds and on window focus.
 * Nothing shows until the first answer arrives, and a failed read says so rather than guess.
 */
export function DraftingStatus() {
  const status = useLlmStatus();
  if (status.isPending) return null;
  if (status.isError && !status.data) {
    return (
      <p aria-live="polite" className="rounded-md border px-3 py-2 text-xs text-muted-foreground">
        Could not check which model writes drafts
      </p>
    );
  }
  if (!status.data) return null;
  const { icon: Icon, className } = LOOK[status.data.mode];
  return (
    <p
      aria-live="polite"
      data-mode={status.data.mode}
      className={cn("flex items-start gap-2 rounded-md border px-3 py-2 text-xs", className)}
    >
      <Icon aria-hidden className="mt-0.5 size-4 shrink-0" />
      <span>{statusLine(status.data)}</span>
    </p>
  );
}
