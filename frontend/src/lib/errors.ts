import { isApiError } from "@/api/client";

/** "the file is larger than 10 MB" becomes "The file is larger than 10 MB." (the backend writes lowercase fragments). */
function asSentence(text: string): string {
  const trimmed = text.trim();
  const sentence = trimmed.charAt(0).toUpperCase() + trimmed.slice(1);
  return /[.!?]$/.test(sentence) ? sentence : `${sentence}.`;
}

/**
 * "Could not [action]. [Reason]." when there is a reason, otherwise "Could not [action]. Try again."
 * (docs/ux-content-rules.md: problem, then reason, then fix).
 */
export function couldNot(action: string, reason?: string | null): string {
  return reason?.trim()
    ? `Could not ${action}. ${asSentence(reason)}`
    : `Could not ${action}. Try again.`;
}

/**
 * What to tell the user when an action failed. The API's `detail` is the reason when it is a plain string
 * and the answer is a refusal (below 500): the backend keeps it free of request data, secrets and stack
 * traces. A server error, a validation list or a network failure gets no reason, only "Try again."
 */
export function errorMessage(error: unknown, action: string): string {
  if (
    isApiError(error) &&
    error.status < 500 &&
    typeof error.body === "object" &&
    error.body !== null
  ) {
    const { detail } = error.body as { detail?: unknown };
    if (typeof detail === "string") return couldNot(action, detail);
  }
  return couldNot(action);
}
