import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "@/api/client";
import type { ReviewDecision } from "@/api/types";
import { LAUNCHES_KEY } from "./useLaunches";
import { SOLUTIONS_KEY, solutionKey } from "./useSolutions";

/**
 * Every decision on every version of one asset, as the API sent it (oldest first). Its key sits under the
 * asset's own (`["solutions", id, "assets", key, "reviews"]`), so whatever refreshes the draft refreshes this.
 */
export function useReviewHistory(solutionId: string, assetKey: string) {
  return useQuery({
    queryKey: solutionKey(solutionId, "assets", assetKey, "reviews"),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/solutions/{solution_id}/assets/{asset_key}/reviews", {
          params: { path: { solution_id: solutionId, asset_key: assetKey } },
        }),
      ),
  });
}

/**
 * `POST /api/asset-versions/{id}/review` (`asset:review`, and the asset's approver role: the API decides).
 * A decision changes what the viewer, the asset pack, the launch's board and the dashboard's counts show, so
 * after it the solutions' queries (the draft, its history and the pack summary), the launches' queries (the
 * board and every launch's readiness) and Activity are read again. It starts no draft.
 */
export function useDecide() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({
      versionId,
      decision,
      comment,
    }: {
      versionId: string;
      decision: ReviewDecision;
      comment?: string;
    }) =>
      unwrap(
        await api.POST("/api/asset-versions/{version_id}/review", {
          params: { path: { version_id: versionId } },
          body: { decision, comment: comment?.trim() ? comment.trim() : null },
        }),
      ),
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: SOLUTIONS_KEY }),
        queryClient.invalidateQueries({ queryKey: LAUNCHES_KEY }),
        queryClient.invalidateQueries({ queryKey: ["activity"] }),
      ]),
  });
}
