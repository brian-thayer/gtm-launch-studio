import { useEffect, useRef } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "@/api/client";
import type { Job } from "@/api/types";
import { fileNameFrom, saveFile } from "@/lib/download";
import { JOBS_POLL_MS } from "@/lib/polling";
import { solutionKey, useRefreshSolutions } from "./useSolutions";

/** A job the worker has not finished. */
export const isActive = (job: Job) => job.status === "queued" || job.status === "running";

/** What the solution's tier asks for. The backend computes it; the UI never does. */
export function usePlan(id: string) {
  return useQuery({
    queryKey: solutionKey(id, "plan"),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/solutions/{solution_id}/plan", {
          params: { path: { solution_id: id } },
        }),
      ),
  });
}

/** Each asset that has a draft: its latest version, its freshness (stale, how severe), and the tier recommendation. */
export function useAssets(id: string) {
  return useQuery({
    queryKey: solutionKey(id, "assets"),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/solutions/{solution_id}/assets", {
          params: { path: { solution_id: id } },
        }),
      ),
  });
}

/**
 * What the asset pack holds now: the drafts by status, and the planned assets with no draft. Its key is its
 * own (not under the draft list's), so `useJobs` refreshes it beside the list when a draft is written, and
 * every solution change refreshes it through the `["solutions"]` prefix.
 */
export function usePackSummary(id: string) {
  return useQuery({
    queryKey: solutionKey(id, "pack"),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/solutions/{solution_id}/pack/summary", {
          params: { path: { solution_id: id } },
        }),
      ),
  });
}

/** The pack's zip: a plain link, so the browser saves the server's file name (`<solution>-pack.zip`). */
export const packUrl = (id: string, formats: "primary" | "all") =>
  `/api/solutions/${id}/pack?formats=${formats}`;

/**
 * One asset's latest draft in full: Markdown, manifest, checks and missing inputs. Its key sits under the
 * draft list's, so whatever refreshes the list (a job writing a draft) refreshes it too.
 */
export function useAsset(id: string, assetKey: string) {
  return useQuery({
    queryKey: solutionKey(id, "assets", assetKey),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/solutions/{solution_id}/assets/{asset_key}", {
          params: { path: { solution_id: id, asset_key: assetKey } },
        }),
      ),
  });
}

/**
 * One version's Markdown, as the server stores it (`render?format=md` is the draft's `rendered_md` as it is),
 * for the version compare. Fetched only once a version is picked (`versionId` is null until then). A version
 * never changes, so it is never stale. The caller offers a compare only for an asset whose formats include `md`.
 */
export function useVersionMarkdown(versionId: string | null) {
  return useQuery({
    queryKey: ["drafts", versionId, "markdown"],
    enabled: versionId !== null,
    staleTime: Infinity,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/drafts/{version_id}/render", {
          params: { path: { version_id: versionId ?? "" }, query: { format: "md" } },
          parseAs: "text",
        }),
      ),
  });
}

/**
 * The newest job of each asset. It polls only while a job is queued or running, then stops. Whenever a job
 * has written a draft, the draft list is read again: that is when new drafts exist.
 */
export function useJobs(id: string) {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: solutionKey(id, "jobs"),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/solutions/{solution_id}/jobs", {
          params: { path: { solution_id: id } },
        }),
      ),
    refetchInterval: (current) => (current.state.data?.some(isActive) ? JOBS_POLL_MS : false),
  });

  // The draft versions the jobs have made so far. When that set changes, a draft was written, so the list of
  // drafts is read again (this also covers a job that was already done the first time it was read).
  const versions = (query.data ?? [])
    .map((job) => job.asset_version_id)
    .filter(Boolean)
    .join(",");
  const seen = useRef<string | null>(null);
  useEffect(() => {
    if (seen.current !== null && seen.current !== versions) {
      void queryClient.invalidateQueries({ queryKey: solutionKey(id, "assets") });
      void queryClient.invalidateQueries({ queryKey: solutionKey(id, "pack") });
    }
    if (query.data) seen.current = versions;
  }, [query.data, versions, id, queryClient]);

  return query;
}

/**
 * `POST .../generate` (`asset:generate`): queue drafting jobs. Without `assetKeys` it queues every asset the
 * plan can draft. `regenerate` queues a new draft even when the same work was queued before.
 */
export function useGenerate(id: string) {
  const refresh = useRefreshSolutions();
  return useMutation({
    mutationFn: async ({
      assetKeys,
      regenerate = false,
    }: {
      assetKeys?: string[];
      regenerate?: boolean;
    }) =>
      unwrap(
        await api.POST("/api/solutions/{solution_id}/generate", {
          params: { path: { solution_id: id } },
          body: { asset_keys: assetKeys ?? null, regenerate },
        }),
      ),
    onSuccess: refresh,
  });
}

/**
 * Fetch one draft in a format the server may refuse to make right now, and hand it to the browser (S40d).
 * Only a few PDFs print at once, so a busy server answers 503. A plain link would then show the browser's own
 * failed download, so the file is fetched first and a failure is shown in the page. It reads and changes
 * nothing on the server.
 */
export function useDownloadDraft() {
  return useMutation({
    mutationFn: async ({ versionId, format }: { versionId: string; format: string }) => {
      const result = await api.GET("/api/drafts/{version_id}/render", {
        params: { path: { version_id: versionId }, query: { format } },
        parseAs: "blob",
      });
      const file = unwrap(result);
      saveFile(file, fileNameFrom(result.response, `draft.${format}`));
    },
  });
}
