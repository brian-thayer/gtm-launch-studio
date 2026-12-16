import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "@/api/client";
import { launchKey, LAUNCHES_KEY } from "./useLaunches";
import { SOLUTIONS_KEY } from "./useSolutions";

/** Every freshness read is under this prefix, so one invalidation refreshes them all. */
export const FRESHNESS_KEY = ["freshness"] as const;

/**
 * `GET /api/asset-versions/{id}/freshness`: how out of date one draft is, exactly: each cited fact that changed
 * or was removed (old and new value, who, through which import, when), each new fact its asset asks for, a tier
 * change, the severity and the history of keeps and deferrals. It is read again on every visit, because a
 * change made on another page (an import, a tier) moves it without touching this query. Read-only: it starts
 * nothing.
 */
export function useFreshness(versionId: string) {
  return useQuery({
    queryKey: [...FRESHNESS_KEY, versionId],
    refetchOnMount: "always",
    queryFn: async () =>
      unwrap(
        await api.GET("/api/asset-versions/{version_id}/freshness", {
          params: { path: { version_id: versionId } },
        }),
      ),
  });
}

/**
 * Keeping or deferring changes what the viewer, the asset list, the pack, the launch's board (a kept approval
 * is done again) and the dashboard's counts show, so after either the solutions' queries, the launches'
 * queries, the freshness reads and Activity are read again. Neither starts a draft.
 */
function useRefreshAfterAction() {
  const queryClient = useQueryClient();
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: FRESHNESS_KEY }),
      queryClient.invalidateQueries({ queryKey: SOLUTIONS_KEY }),
      queryClient.invalidateQueries({ queryKey: LAUNCHES_KEY }),
      queryClient.invalidateQueries({ queryKey: ["activity"] }),
    ]);
}

/**
 * `POST /api/asset-versions/{id}/keep`: say the draft is still right, so the facts and tier as they are now
 * become what it is measured against and any approval stays. It needs the asset's approver role (the API
 * decides: a 403 names the roles) and a reason (a blank one is a 422).
 */
export function useKeepCurrent() {
  const refresh = useRefreshAfterAction();
  return useMutation({
    mutationFn: async ({ versionId, reason }: { versionId: string; reason: string }) =>
      unwrap(
        await api.POST("/api/asset-versions/{version_id}/keep", {
          params: { path: { version_id: versionId } },
          body: { reason: reason.trim() },
        }),
      ),
    onSuccess: refresh,
  });
}

/**
 * `POST /api/asset-versions/{id}/defer` (`asset:generate`): choose to wait on a stale draft. The reason is
 * optional. The API holds the deferral until another change arrives.
 */
export function useDefer() {
  const refresh = useRefreshAfterAction();
  return useMutation({
    mutationFn: async ({ versionId, reason }: { versionId: string; reason: string }) =>
      unwrap(
        await api.POST("/api/asset-versions/{version_id}/defer", {
          params: { path: { version_id: versionId } },
          body: { reason: reason.trim() || null },
        }),
      ),
    onSuccess: refresh,
  });
}

/**
 * `GET /api/launches/{id}/imports/{import_id}/impact`: per solution, the assets that import made stale, with
 * each one's severity now. It is fetched when asked for (`importId` is null until a row is opened), and sits
 * under the launch's own key so anything that refreshes the launch refreshes it.
 */
export function useImportImpact(launchId: string, importId: string | null) {
  return useQuery({
    queryKey: [...launchKey(launchId), "imports", importId, "impact"],
    enabled: importId !== null,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/launches/{launch_id}/imports/{import_id}/impact", {
          params: { path: { launch_id: launchId, import_id: importId ?? "" } },
        }),
      ),
  });
}
