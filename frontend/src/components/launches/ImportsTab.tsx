import { useState } from "react";
import { FileClock } from "lucide-react";
import type { ImportRecord } from "@/api/types";
import { BrandIcon, EmptyState } from "@/components/brand";
import { ChangeReport } from "@/components/imports/ChangeReport";
import { ErrorAlert } from "@/components/solutions/shared";
import { Button } from "@/components/ui/button";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useLaunchImports } from "@/hooks/useImports";
import { errorMessage } from "@/lib/errors";
import { formatDateTime, relativeTime } from "@/lib/time";

const plural = (count: number, noun: string) => `${count} ${noun}${count === 1 ? "" : "s"}`;

/** The counts the API gave for this launch only: a file can span several launches. */
function summaryText({ summary }: ImportRecord) {
  return `${summary.solutions_created} created, ${summary.solutions_updated} updated, ${summary.solutions_unchanged} unchanged. ${plural(summary.facts_added, "fact")} added, ${summary.facts_changed} changed, ${summary.facts_retired} retired`;
}

/**
 * The launch's Aha! imports, newest first: when, who, which file and the counts. A row opens its change
 * report (per solution, the facts added, changed and retired). An import that changed nothing leaves no
 * record, so it is not listed.
 */
export function ImportsTab({ launchId }: { launchId: string }) {
  const imports = useLaunchImports(launchId);
  const [openId, setOpenId] = useState<string | null>(null);

  if (imports.isPending) return <p role="status">Loading imports...</p>;
  if (imports.isError) {
    return <ErrorAlert>{errorMessage(imports.error, "load imports")}</ErrorAlert>;
  }
  if (imports.data.length === 0) {
    return (
      <EmptyState
        icon={<BrandIcon slot="empty" fallback={FileClock} />}
        title="No imports yet"
        description="Imports that add or change this launch's solutions appear here, with the facts each one changed. Select Import from Aha! to start."
      />
    );
  }
  return (
    <Table aria-label="Imports">
      <TableHeader>
        <TableRow>
          <TableHead>When</TableHead>
          <TableHead>Who</TableHead>
          <TableHead>File</TableHead>
          <TableHead>Summary</TableHead>
          <TableHead>
            <span className="sr-only">Actions</span>
          </TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {imports.data.flatMap((record) => {
          const open = openId === record.id;
          const when = formatDateTime(record.at);
          return [
            <TableRow key={record.id}>
              <TableCell>
                <time dateTime={record.at} title={relativeTime(record.at)}>
                  {when}
                </time>
              </TableCell>
              <TableCell>{record.imported_by.display_name}</TableCell>
              <TableCell className="max-w-56 whitespace-normal">
                {record.filename}
                <span className="block text-xs text-muted-foreground">Sheet: {record.sheet}</span>
              </TableCell>
              <TableCell className="max-w-72 whitespace-normal">{summaryText(record)}</TableCell>
              <TableCell>
                <Button
                  size="sm"
                  variant="outline"
                  aria-expanded={open}
                  aria-label={`${open ? "Hide" : "Show"} changes for ${record.filename}, ${when}`}
                  onClick={() => setOpenId(open ? null : record.id)}
                >
                  {open ? "Hide changes" : "Show changes"}
                </Button>
              </TableCell>
            </TableRow>,
            open && (
              <TableRow key={`${record.id}-changes`}>
                <TableCell colSpan={5} className="whitespace-normal">
                  <ChangeReport launchId={launchId} importId={record.id} impact />
                </TableCell>
              </TableRow>
            ),
          ];
        })}
      </TableBody>
    </Table>
  );
}
