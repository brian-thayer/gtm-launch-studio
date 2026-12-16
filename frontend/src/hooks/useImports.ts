import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "@/api/client";
import { launchKey } from "@/hooks/useLaunches";

// Under the launch's own key, so the launches' prefix invalidation after an import refreshes them too.
const importsKey = (launchId: string) => [...launchKey(launchId), "imports"];

/**
 * `GET /api/launches/{id}/imports`: the launch's Aha! imports, newest first. An unknown launch gets a 404.
 * `enabled: false` reads nothing (the draft viewer names an import only when a fact changed through one).
 */
export function useLaunchImports(launchId: string, { enabled = true }: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: importsKey(launchId),
    enabled,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/launches/{launch_id}/imports", {
          params: { path: { launch_id: launchId } },
        }),
      ),
  });
}

/** `GET .../imports/{id}/changes`: what one import did to each of the launch's solutions. Fetched when asked for. */
export function useImportChanges(launchId: string, importId: string | null) {
  return useQuery({
    queryKey: [...importsKey(launchId), importId, "changes"],
    enabled: importId !== null,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/launches/{launch_id}/imports/{import_id}/changes", {
          params: { path: { launch_id: launchId, import_id: importId ?? "" } },
        }),
      ),
  });
}
