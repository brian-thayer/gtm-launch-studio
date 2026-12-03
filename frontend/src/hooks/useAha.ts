import { useMutation } from "@tanstack/react-query";
import { api, unwrap } from "@/api/client";
import type { AhaImportRequest, AhaImportResult, AhaPreview } from "@/api/types";
import { useRefreshSolutions } from "@/hooks/useSolutions";
import { fileBodySerializer } from "@/lib/upload";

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
