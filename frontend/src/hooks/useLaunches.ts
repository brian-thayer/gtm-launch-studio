import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "@/api/client";
import { SOLUTIONS_KEY } from "@/hooks/useSolutions";

// The list is `["launches"]` and everything about one launch is `["launches", id]`, so one invalidation by
// prefix refreshes whatever is on screen (the same shape as the solutions' keys).
export const LAUNCHES_KEY = ["launches"] as const;
export const launchKey = (id: string) => [...LAUNCHES_KEY, id];

/**
 * After any change: the launches' queries are stale, and so is the activity feed (every change is audited).
 * A change that moves or adds a solution also makes the solutions' queries stale (`solutions: true`).
 */
export function useRefreshLaunches() {
  const queryClient = useQueryClient();
  return ({ solutions = false }: { solutions?: boolean } = {}) =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: LAUNCHES_KEY }),
      queryClient.invalidateQueries({ queryKey: ["activity"] }),
      solutions ? queryClient.invalidateQueries({ queryKey: SOLUTIONS_KEY }) : undefined,
    ]);
}

/**
 * `GET /api/launches`: every launch, newest first, each with its
 * readiness. The readiness follows drafts made on a solution's own page, so every visit to Home reads it again.
 */
export function useLaunches() {
  return useQuery({
    queryKey: LAUNCHES_KEY,
    refetchOnMount: "always",
    queryFn: async () => unwrap(await api.GET("/api/launches")),
  });
}

/**
 * One launch with its members, Aha! names and the warnings about its name. An unknown launch gets a 404. With no
 * `id` (a solution that is in no launch) nothing is asked.
 */
export function useLaunch(id: string | null | undefined) {
  return useQuery({
    queryKey: launchKey(id ?? ""),
    enabled: Boolean(id),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/launches/{launch_id}", { params: { path: { launch_id: id ?? "" } } }),
      ),
  });
}

/** `POST /api/launches` (`context:write`). The answer carries the name warnings: the launch exists either way. */
export function useCreateLaunch() {
  const refresh = useRefreshLaunches();
  return useMutation({
    mutationFn: async (launch: { name: string; description: string; targetDate: string }) =>
      unwrap(
        await api.POST("/api/launches", {
          body: {
            name: launch.name,
            description: launch.description || null,
            target_date: launch.targetDate || null,
          },
        }),
      ),
    onSuccess: () => refresh(),
  });
}

/** Rename the launch (an owner or an administrator). */
export function useRenameLaunch(id: string) {
  const refresh = useRefreshLaunches();
  return useMutation({
    mutationFn: async (name: string) =>
      unwrap(
        await api.PATCH("/api/launches/{launch_id}", {
          params: { path: { launch_id: id } },
          body: { name },
        }),
      ),
    onSuccess: () => refresh(),
  });
}

/** Archive the launch (an owner or an administrator). It leaves the dashboard; its solutions stay. */
export function useArchiveLaunch(id: string) {
  const refresh = useRefreshLaunches();
  return useMutation({
    mutationFn: async () =>
      unwrap(
        await api.POST("/api/launches/{launch_id}/archive", {
          params: { path: { launch_id: id } },
        }),
      ),
    onSuccess: () => refresh(),
  });
}

/** Add a person, or change the role of one who is in the launch (an owner or an administrator). */
export function useAddMember(id: string) {
  const refresh = useRefreshLaunches();
  return useMutation({
    mutationFn: async (member: { userId: string; role: "owner" | "member" }) =>
      unwrap(
        await api.POST("/api/launches/{launch_id}/members", {
          params: { path: { launch_id: id } },
          body: { user_id: member.userId, role: member.role },
        }),
      ),
    onSuccess: () => refresh(),
  });
}

/** Take a person out of the launch. The last owner can't be removed: the API answers 409 with the reason. */
export function useRemoveMember(id: string) {
  const refresh = useRefreshLaunches();
  return useMutation({
    mutationFn: async (userId: string) =>
      unwrap(
        await api.DELETE("/api/launches/{launch_id}/members/{user_id}", {
          params: { path: { launch_id: id, user_id: userId } },
        }),
      ),
    onSuccess: () => refresh(),
  });
}

/** Forget an Aha! launch name saved for this launch. */
export function useRemoveAlias(id: string) {
  const refresh = useRefreshLaunches();
  return useMutation({
    mutationFn: async (aliasId: string) =>
      unwrap(
        await api.DELETE("/api/launches/{launch_id}/aliases/{alias_id}", {
          params: { path: { launch_id: id, alias_id: aliasId } },
        }),
      ),
    onSuccess: () => refresh(),
  });
}

/** Put a solution in a launch, or move it between two. It needs an owner of every launch it leaves or enters. */
export function useMoveSolution() {
  const refresh = useRefreshLaunches();
  return useMutation({
    mutationFn: async ({ solutionId, launchId }: { solutionId: string; launchId: string }) =>
      unwrap(
        await api.PUT("/api/solutions/{solution_id}/launch", {
          params: { path: { solution_id: solutionId } },
          body: { launch_id: launchId },
        }),
      ),
    onSuccess: () => refresh({ solutions: true }),
  });
}

/**
 * `GET /api/users?q=`: active people whose name contains `q`, for the member picker. Nothing is fetched while
 * `enabled` is false. The previous results stay on screen while the next ones load.
 */
export function useUserSearch(query: string, { enabled }: { enabled: boolean }) {
  return useQuery({
    queryKey: ["users", query],
    enabled,
    placeholderData: keepPreviousData,
    queryFn: async () => unwrap(await api.GET("/api/users", { params: { query: { q: query } } })),
  });
}
