import { useEffect, useRef } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "@/api/client";
import type { Board } from "@/api/types";
import { JOBS_POLL_MS } from "@/lib/polling";
import { LAUNCHES_KEY, launchKey, useRefreshLaunches } from "./useLaunches";
import { SOLUTIONS_KEY } from "./useSolutions";

// The board sits under `["launches", id, "board"]`, so the launches' prefix invalidation (an import, a member
// added) refreshes it too.
export const boardKey = (launchId: string) => [...launchKey(launchId), "board"];

/** A cell the worker has not finished: its job is queued or running. */
const isDrafting = (board: Board | undefined) =>
  board?.cells.some((cell) => cell.status === "drafting") ?? false;

/**
 * The launch's board as the API computed it. It is a read model of the plan, the drafts and the jobs, so it is
 * read again on every visit (`refetchOnMount: "always"`: a tier set or an asset drafted on a solution's own
 * page changes it without touching this query), and it polls only while a cell is drafting. When the last
 * drafting cell finishes, the dashboard's readiness, the solutions' drafts and the activity feed are stale.
 */
export function useBoard(launchId: string) {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: boardKey(launchId),
    refetchOnMount: "always",
    queryFn: async () =>
      unwrap(
        await api.GET("/api/launches/{launch_id}/board", {
          params: { path: { launch_id: launchId } },
        }),
      ),
    refetchInterval: (current) => (isDrafting(current.state.data) ? JOBS_POLL_MS : false),
  });

  const drafting = isDrafting(query.data);
  const wasDrafting = useRef(false);
  useEffect(() => {
    if (wasDrafting.current && !drafting) {
      void queryClient.invalidateQueries({ queryKey: LAUNCHES_KEY, exact: true });
      void queryClient.invalidateQueries({ queryKey: SOLUTIONS_KEY });
      void queryClient.invalidateQueries({ queryKey: ["activity"] });
    }
    wasDrafting.current = drafting;
  }, [drafting, queryClient]);

  return query;
}

export interface DraftMissingRequest {
  /** Only these solutions. Left out: every solution of the launch. */
  solutionIds?: string[];
  /** Only these assets. Left out: every planned asset. */
  assetKeys?: string[];
  /** Count the drafts and queue nothing. */
  dryRun: boolean;
}

/**
 * `POST /api/launches/{id}/generate` (`asset:generate`): the drafts the launch is missing. A dry run answers 200
 * with the count and writes nothing; the real request answers 202 and the board starts polling. Over the
 * per-request limit it answers 422 with a reason that names the limit (an `ApiError`).
 */
export function useDraftMissing(launchId: string) {
  const refresh = useRefreshLaunches();
  return useMutation({
    mutationFn: async ({ solutionIds, assetKeys, dryRun }: DraftMissingRequest) =>
      unwrap(
        await api.POST("/api/launches/{launch_id}/generate", {
          params: { path: { launch_id: launchId } },
          body: {
            scope: "missing",
            solution_ids: solutionIds ?? null,
            asset_keys: assetKeys ?? null,
            dry_run: dryRun,
            include_deferred: false,
          },
        }),
      ),
    // A dry run changes nothing, so only the real request makes the launch's queries stale.
    onSuccess: (_result, request) => (request.dryRun ? undefined : refresh({ solutions: true })),
  });
}
