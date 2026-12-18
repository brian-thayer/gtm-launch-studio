import { useLlmStatus } from "@/hooks/useLlmStatus";
import { callNote } from "@/lib/llm";

/**
 * One line under an action that queues drafts, saying what will happen: placeholder text in mock mode, a real
 * call that costs money (with the count when the API gave one), drafts waiting when no worker runs.
 * Nothing shows until the status is known.
 */
export function ModelCallNote({ calls = null, id }: { calls?: number | null; id?: string }) {
  const note = callNote(useLlmStatus().data, calls);
  if (!note) return null;
  return (
    <p id={id} className="text-sm text-muted-foreground">
      {note}
    </p>
  );
}
