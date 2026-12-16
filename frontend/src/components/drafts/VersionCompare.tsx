import { useId, useMemo, useState } from "react";
import type { ReactNode } from "react";
import type { DiffKind } from "@/lib/diff";
import { diffLines } from "@/lib/diff";
import type { AssetDetail } from "@/api/types";
import { ErrorAlert, FieldLabel } from "@/components/solutions/shared";
import { Select } from "@/components/ui/select";
import { useVersionMarkdown } from "@/hooks/useGeneration";
import { errorMessage } from "@/lib/errors";
import { plural } from "@/lib/text";
import { formatDateTime } from "@/lib/time";
import { cn } from "@/lib/utils";

// Each kind is a marker character and a spoken word, with a tint as a third cue: never colour alone.
const MARK: Record<DiffKind, { symbol: string; word: string; className: string }> = {
  same: { symbol: " ", word: "", className: "" },
  added: { symbol: "+", word: "Added: ", className: "bg-success/15" },
  removed: { symbol: "-", word: "Removed: ", className: "bg-destructive/10" },
};

/**
 * A redline of the Markdown of two versions of one draft: every line of the newer text, with the lines it
 * added marked `+` and the lines it dropped from the older one marked `-` (a spoken "Added:" or "Removed:"
 * too). The diff runs here over the two strings the API sent (`lib/diff.ts`); no business rule is involved.
 */
export function VersionCompare({
  fromLabel,
  toLabel,
  before,
  after,
}: {
  /** The older text's name, "version 1". */
  fromLabel: string;
  /** The newer text's name, "version 2". */
  toLabel: string;
  before: string;
  after: string;
}) {
  const diff = useMemo(() => diffLines(before, after), [before, after]);
  if (diff === null) {
    return (
      <p className="text-sm text-muted-foreground">
        These versions differ in too many places to compare here. Download both and compare the
        files.
      </p>
    );
  }
  const added = diff.filter((line) => line.kind === "added").length;
  const removed = diff.filter((line) => line.kind === "removed").length;
  if (added + removed === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        No differences between {fromLabel} and {toLabel}.
      </p>
    );
  }
  return (
    <div className="space-y-2">
      <p className="text-sm">
        From {fromLabel} to {toLabel}: {plural(added, "line")} added, {plural(removed, "line")}{" "}
        removed. Lines marked + are new, and lines marked - were removed.
      </p>
      <div
        role="region"
        aria-label={`Changes from ${fromLabel} to ${toLabel}`}
        // A scrolling box has to be reachable by keyboard to be scrolled.
        tabIndex={0}
        className="max-h-96 overflow-auto rounded-md border"
      >
        <ul className="font-mono text-xs">
          {diff.map((line, index) => {
            const mark = MARK[line.kind];
            return (
              <li key={index} className={cn("flex gap-2 px-2 py-0.5", mark.className)}>
                <span aria-hidden className="w-3 shrink-0 select-none">
                  {mark.symbol}
                </span>
                {mark.word && <span className="sr-only">{mark.word}</span>}
                <span className="break-words whitespace-pre-wrap">{line.text || " "}</span>
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}

/**
 * The compare control of the draft viewer: pick an earlier version of this asset and see what the newest one
 * changed in it. The newest version's Markdown is already on the page (`rendered_md`); the earlier one is read
 * only once picked. The viewer offers it only for an asset whose formats include Markdown.
 */
export function CompareVersions({ detail, headingId }: { detail: AssetDetail; headingId: string }) {
  const [picked, setPicked] = useState<string | null>(null);
  const selectId = useId();
  const earlier = detail.older_versions.find((version) => version.id === picked);
  const text = useVersionMarkdown(picked);
  const newest = detail.asset.latest;

  let body: ReactNode = null;
  if (earlier && text.isPending) {
    body = <p role="status">Loading version {earlier.version}...</p>;
  } else if (earlier && text.isError) {
    body = <ErrorAlert>{errorMessage(text.error, `load version ${earlier.version}`)}</ErrorAlert>;
  } else if (earlier && text.isSuccess) {
    body = (
      <VersionCompare
        fromLabel={`version ${earlier.version}`}
        toLabel={`version ${newest.version}`}
        before={text.data}
        after={detail.rendered_md}
      />
    );
  }

  return (
    <section aria-labelledby={headingId} className="space-y-2">
      <h4 id={headingId} className="font-medium">
        Compare versions
      </h4>
      <div className="space-y-1">
        <FieldLabel htmlFor={selectId}>Compare version {newest.version} with</FieldLabel>
        <Select
          id={selectId}
          className="max-w-xs"
          value={picked ?? ""}
          onChange={(event) => setPicked(event.target.value || null)}
        >
          <option value="">Choose an earlier version</option>
          {detail.older_versions.map((version) => (
            <option key={version.id} value={version.id}>
              Version {version.version}, {formatDateTime(version.created_at)}
            </option>
          ))}
        </Select>
      </div>
      {body}
    </section>
  );
}
