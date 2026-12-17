import { Download, PackageOpen } from "lucide-react";
import { ErrorAlert } from "@/components/solutions/shared";
import { Button } from "@/components/ui/button";
import { packUrl, usePackSummary } from "@/hooks/useGeneration";
import { errorMessage } from "@/lib/errors";

/**
 * The asset pack: one zip with the latest draft of every asset, laid out by audience, with a manifest. The
 * summary is the API's: how many drafts, how many have each status, and which planned assets have no draft.
 * Both downloads are plain links, so the browser saves the server's file name. Nothing here approves, changes
 * or generates anything.
 */
export function PackPanel({ solutionId }: { solutionId: string }) {
  const summary = usePackSummary(solutionId);
  if (summary.isPending) return <p role="status">Loading asset pack...</p>;
  if (summary.isError)
    return <ErrorAlert>{errorMessage(summary.error, "load asset pack")}</ErrorAlert>;
  const { drafts, by_status: byStatus, missing } = summary.data;
  if (drafts === 0) return null;

  return (
    <section
      aria-labelledby="pack-heading"
      className="space-y-3 rounded-md border p-4"
      data-testid="asset-pack"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1">
          <h3 id="pack-heading" className="flex items-center gap-2 text-lg">
            <PackageOpen aria-hidden className="size-5" />
            Asset pack
          </h3>
          <p className="text-sm text-muted-foreground">
            {drafts === 1 ? "1 draft" : `${drafts} drafts`}, in a zip with a manifest. Each file is
            the asset&apos;s main format; the all-formats pack adds the others. The manifest lists
            any file that could not be made.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button asChild>
            <a href={packUrl(solutionId, "primary")} download>
              <Download aria-hidden />
              Download pack
            </a>
          </Button>
          <Button asChild variant="outline">
            <a href={packUrl(solutionId, "all")} download>
              <Download aria-hidden />
              Download pack, all formats
            </a>
          </Button>
        </div>
      </div>

      <ul aria-label="Drafts by status" className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
        {byStatus.map((status) => (
          <li key={status.status}>
            {status.label}: {status.count}
          </li>
        ))}
      </ul>

      {missing.length > 0 && (
        <div className="space-y-1 text-sm">
          <h4 className="font-medium">Not in the pack</h4>
          <ul className="list-disc pl-5">
            {missing.map((asset) => (
              <li key={asset.asset_key}>
                {asset.name}: {asset.reason}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
