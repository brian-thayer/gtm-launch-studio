import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "@/api/client";
import type { DocumentUpload } from "@/api/types";
import { fileBodySerializer } from "@/lib/upload";

// Everything about one solution sits under `["solutions", id, ...]`, and the list is `["solutions"]`, so one
// invalidation by prefix refreshes whatever is on screen.
export const SOLUTIONS_KEY = ["solutions"] as const;
export const solutionKey = (id: string, ...rest: string[]) => [...SOLUTIONS_KEY, id, ...rest];

/** After any change: the solutions' queries are stale, and so is the activity feed (every change is audited). */
export function useRefreshSolutions() {
  const queryClient = useQueryClient();
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: SOLUTIONS_KEY }),
      queryClient.invalidateQueries({ queryKey: ["activity"] }),
    ]);
}

/** `GET /api/solutions`: every solution the person can open, newest first. */
export function useSolutions() {
  return useQuery({
    queryKey: SOLUTIONS_KEY,
    queryFn: async () => unwrap(await api.GET("/api/solutions")),
  });
}

export function useSolution(id: string) {
  return useQuery({
    queryKey: solutionKey(id),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/solutions/{solution_id}", { params: { path: { solution_id: id } } }),
      ),
  });
}

/** The solution's facts at their current versions, by source then keypath. */
export function useFacts(id: string) {
  return useQuery({
    queryKey: solutionKey(id, "facts"),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/solutions/{solution_id}/facts", {
          params: { path: { solution_id: id } },
        }),
      ),
  });
}

/**
 * Creates a solution. With a `launchId` it is created inside that launch (`POST /api/launches/{id}/solutions`,
 * which needs membership), otherwise in no launch. A launch's solutions are read from the solutions list, so
 * refreshing that list is all either path needs.
 */
export function useCreateSolution(launchId?: string) {
  const refresh = useRefreshSolutions();
  return useMutation({
    mutationFn: async (name: string) =>
      launchId
        ? unwrap(
            await api.POST("/api/launches/{launch_id}/solutions", {
              params: { path: { launch_id: launchId } },
              body: { name },
            }),
          )
        : unwrap(await api.POST("/api/solutions", { body: { name } })),
    onSuccess: refresh,
  });
}

export function useAddNote(id: string) {
  const refresh = useRefreshSolutions();
  return useMutation({
    mutationFn: async (note: { text: string; title?: string }) =>
      unwrap(
        await api.POST("/api/solutions/{solution_id}/notes", {
          params: { path: { solution_id: id } },
          body: { text: note.text, title: note.title || null },
        }),
      ),
    onSuccess: refresh,
  });
}

/** One multipart upload. The answer says `already_present` when the same bytes are already in the solution. */
export function useAddDocument(id: string) {
  const refresh = useRefreshSolutions();
  return useMutation({
    mutationFn: async (file: File): Promise<DocumentUpload> =>
      unwrap(
        await api.POST("/api/solutions/{solution_id}/documents", {
          params: { path: { solution_id: id } },
          // The generated body type calls the binary field a string: the serializer sends the real file.
          body: { file: file as unknown as string },
          bodySerializer: fileBodySerializer,
        }),
      ),
    onSuccess: refresh,
  });
}

export function useRemoveSource(id: string) {
  const refresh = useRefreshSolutions();
  return useMutation({
    mutationFn: async (sourceId: string) =>
      unwrap(
        await api.DELETE("/api/solutions/{solution_id}/sources/{source_id}", {
          params: { path: { solution_id: id, source_id: sourceId } },
        }),
      ),
    onSuccess: refresh,
  });
}

/**
 * Opts the solution into an optional asset of its tier, or out of it (`context:write`). It is audited and
 * changes the plan only: it starts no drafts.
 */
export function useSetOptionalAsset(id: string) {
  const refresh = useRefreshSolutions();
  return useMutation({
    mutationFn: async ({ assetKey, optedIn }: { assetKey: string; optedIn: boolean }) =>
      unwrap(
        await api.PUT("/api/solutions/{solution_id}/optional-assets/{asset_key}", {
          params: { path: { solution_id: id, asset_key: assetKey } },
          body: { opted_in: optedIn },
        }),
      ),
    onSuccess: refresh,
  });
}

/** Sets the tier. It is audited and starts nothing: drafting is a separate, explicit action. */
export function useSetTier(id: string) {
  const refresh = useRefreshSolutions();
  return useMutation({
    mutationFn: async (tierKey: string) =>
      unwrap(
        await api.PUT("/api/solutions/{solution_id}/tier", {
          params: { path: { solution_id: id } },
          body: { tier_key: tierKey },
        }),
      ),
    onSuccess: refresh,
  });
}
