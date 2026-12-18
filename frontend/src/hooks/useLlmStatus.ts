import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "@/api/client";

/**
 * How often the shell asks again which model drafting uses. It is not in `lib/polling.ts` on purpose: many tests
 * replace that module with a factory that has only `JOBS_POLL_MS`, and the shell reads this on every page.
 */
export const LLM_STATUS_POLL_MS = 15_000;

/**
 * Which model the worker will draft with (S46e): `mock`, `bedrock` (real, costs money), `none` (no worker is
 * running, so drafts wait) or `mixed`. It is the **worker's** word, from its heartbeat, not the API's settings.
 * It is read again every 15 seconds and when the window gets focus, so a worker restarted in real mode shows
 * within moments. Every action that queues drafts reads it to say what will happen.
 */
export function useLlmStatus() {
  return useQuery({
    queryKey: ["llm", "status"],
    queryFn: async () => unwrap(await api.GET("/api/llm/status")),
    refetchInterval: LLM_STATUS_POLL_MS,
    refetchOnWindowFocus: true,
    staleTime: 0,
  });
}
