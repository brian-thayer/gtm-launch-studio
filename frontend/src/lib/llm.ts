import type { LlmStatus } from "@/api/types";
import { plural } from "@/lib/text";

/**
 * The words for what drafting will do (S46e). The mode itself is the API's (`GET /api/llm/status`, from the
 * worker's own heartbeat): nothing here decides it, and the UI keeps no list of models.
 */

export const MOCK_NOTE = "Mock mode: drafts are placeholder text.";
export const NO_WORKER_NOTE =
  "No worker is running: the drafts will wait in the queue until one starts.";
export const WORKERS_DISAGREE_NOTE =
  "Workers disagree: check the worker windows. A draft may call Claude on Amazon Bedrock, which costs money.";

/**
 * True when a request would (or may) call a real model, so the person is asked first. A status that is not
 * known yet, or could not be read, counts as real: the backend makes the same choice (anything not known to be
 * the mock is real), and asking once too often costs a click while not asking can cost money.
 */
export const asksFirst = (status: LlmStatus | undefined) =>
  status === undefined || status.mode === "bedrock" || status.mode === "mixed";

/** "Claude on Amazon Bedrock, {model}" or without the model when the worker did not name one. */
export const modelName = (status: LlmStatus) =>
  status.model_label
    ? `Claude on Amazon Bedrock, ${status.model_label}`
    : "Claude on Amazon Bedrock";

/** The shell's line: what drafts are written by. */
export function statusLine(status: LlmStatus): string {
  switch (status.mode) {
    case "mock":
      return "Drafts: mock model (placeholder text, free)";
    case "bedrock":
      return `Drafts: ${modelName(status)} (costs money)`;
    case "none":
      return "No worker is running: drafts wait in the queue";
    case "mixed":
      return "Workers disagree: check the worker windows";
  }
}

/**
 * What an action that queues drafts says about itself. `calls` is how many model calls it makes (the API's
 * count: the dry run's total or the plan's `to_draft`), null when it isn't known yet.
 */
export function callNote(
  status: LlmStatus | undefined,
  calls: number | null = null,
): string | null {
  if (!status) return null;
  switch (status.mode) {
    case "mock":
      return MOCK_NOTE;
    case "none":
      return NO_WORKER_NOTE;
    case "mixed":
      return WORKERS_DISAGREE_NOTE;
    case "bedrock":
      return calls === null
        ? `This calls ${modelName(status)} and costs money.`
        : `This makes ${plural(calls, "call")} to Amazon Bedrock (${status.model_label ?? "Claude"}) and costs money.`;
  }
}

/** The question before a real call: what is asked, how many calls it makes, and that it costs money. */
export function askText(status: LlmStatus | undefined, calls: number | null): string {
  const count = calls === null ? "calls" : plural(calls, "call");
  if (!status) {
    return `Could not check which model writes drafts. This may make ${count} to Amazon Bedrock, which costs money.`;
  }
  return status.mode === "mixed"
    ? `The workers disagree, so this may make ${count} to Amazon Bedrock, which costs money.`
    : `This makes ${count} to Amazon Bedrock${status.model_label ? ` (${status.model_label})` : ""} and costs money.`;
}
