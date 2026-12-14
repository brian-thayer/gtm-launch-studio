import { useMutation } from "@tanstack/react-query";
import { api, unwrap } from "@/api/client";
import type {
  AhaImportRequest,
  AhaImportResult,
  AhaPreview,
  LaunchImportRequest,
  LaunchImportResult,
  LaunchPreview,
} from "@/api/types";
import { useRefreshLaunches } from "@/hooks/useLaunches";
import { useRefreshSolutions } from "@/hooks/useSolutions";
import { fileBodySerializer } from "@/lib/upload";

/** The API's largest page of rows (`MAX_PAGE_SIZE`). */
const PREVIEW_PAGE_SIZE = 200;

/**
 * `POST /api/aha/preview`: stores the file and says how each column of one row would be read. Nothing is
 * imported. The file is sent again for every sheet or row, because the server keeps no state between calls;
 * without `sheet` and `row` it shows the first sheet with data and its first row.
 */
export function useAhaPreview() {
  return useMutation({
    mutationFn: async ({
      file,
      sheet,
      row,
    }: {
      file: File;
      sheet?: string;
      row?: number;
    }): Promise<AhaPreview> =>
      unwrap(
        await api.POST("/api/aha/preview", {
          params: { query: { sheet, row } },
          body: { file: file as unknown as string },
          bodySerializer: fileBodySerializer,
        }),
      ),
  });
}

/**
 * `POST /api/aha/import`: one row becomes facts, in a new solution (no `solution_id`) or an existing one. It
 * never sets the tier and starts no drafts. The solutions' queries and the activity feed go stale after it.
 */
export function useAhaImport() {
  const refresh = useRefreshSolutions();
  return useMutation({
    mutationFn: async (body: AhaImportRequest): Promise<AhaImportResult> =>
      unwrap(await api.POST("/api/aha/import", { body })),
    onSuccess: refresh,
  });
}

/**
 * `POST /api/aha/launch-preview`: stores the file and shows it as a launch import would treat it: the launch
 * groups and every row with how it matches a solution. Nothing is imported. The endpoint takes the file itself,
 * not a `blob_key`, and answers a page of rows at a time, so this sends the file once per page of 200 and
 * returns every row. A sheet may have up to 5,000 rows (the import cap is 500), so a big file is up to 25
 * uploads one after another; a `blob_key` option on the endpoint is the fix. The wizard then pages and
 * searches them on screen, and needs every row's index to import. `launchId` keeps only the groups that
 * name that launch. A preview reads the person's launches and solutions, so they are read again after it.
 */
export function useLaunchImportPreview() {
  const refresh = useRefreshLaunches();
  return useMutation({
    mutationFn: async ({
      file,
      sheet,
      launchId,
    }: {
      file: File;
      sheet?: string;
      launchId?: string;
    }): Promise<LaunchPreview> => {
      const page = async (n: number) =>
        unwrap(
          await api.POST("/api/aha/launch-preview", {
            params: {
              query: { sheet, launch_id: launchId, page: n, page_size: PREVIEW_PAGE_SIZE },
            },
            body: { file: file as unknown as string },
            bodySerializer: fileBodySerializer,
          }),
        );
      const first = await page(1);
      const rows = [...first.rows];
      for (let n = 2; rows.length < first.total_rows; n += 1) {
        const next = await page(n);
        if (next.rows.length === 0) break;
        rows.push(...next.rows);
      }
      return { ...first, rows };
    },
    onSuccess: () => refresh({ solutions: true }),
  });
}

/**
 * `POST /api/aha/launch-import`: the ticked rows become solutions in one transaction, in the launches each group
 * was given. A tier is set only where a row asked, and nothing is drafted. The launches' and solutions'
 * queries (and the imports history under each launch) go stale after it.
 */
export function useLaunchImport() {
  const refresh = useRefreshLaunches();
  return useMutation({
    mutationFn: async (body: LaunchImportRequest): Promise<LaunchImportResult> =>
      unwrap(await api.POST("/api/aha/launch-import", { body })),
    onSuccess: () => refresh({ solutions: true }),
  });
}
