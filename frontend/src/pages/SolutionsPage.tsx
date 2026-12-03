import { Link } from "@tanstack/react-router";
import { Layers } from "lucide-react";
import { isApiError } from "@/api/client";
import { AhaImportButton, AhaImportDialog } from "@/components/AhaImportDialog";
import { BrandIcon, EmptyState, PageHeader } from "@/components/brand";
import { ForbiddenPage } from "@/components/ForbiddenPage";
import { CreateSolutionDialog } from "@/components/solutions/CreateSolutionDialog";
import { ErrorAlert } from "@/components/solutions/shared";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useTiers } from "@/hooks/useCatalog";
import { can, useMe } from "@/hooks/useMe";
import { useSolutions } from "@/hooks/useSolutions";
import { errorMessage } from "@/lib/errors";
import { formatDateTime, relativeTime } from "@/lib/time";

/** Every solution, newest first. A solution is one product or feature whose launch assets get drafted. */
export function SolutionsPage() {
  const { data: me } = useMe();
  const solutions = useSolutions();
  const { tierLabel } = useTiers();
  const canWrite = can(me, "context:write");

  // The backend answers 403 when the user lacks solution:read, even if the menu was shown.
  if (isApiError(solutions.error) && solutions.error.status === 403) {
    return <ForbiddenPage what="solutions" />;
  }

  // The import dialog wraps the page, so it stays open while the empty state gives way to the list.
  return (
    <AhaImportDialog>
      <section className="space-y-6">
        <PageHeader
          title="Solutions"
          description="Each solution holds the context its launch assets are drafted from."
          icon={<BrandIcon slot="solutions" fallback={Layers} />}
          actions={
            solutions.data && solutions.data.length > 0 ? (
              <>
                <CreateSolutionDialog disabled={!canWrite} describedBy="create-permission" />
                <AhaImportButton describedBy="create-permission" />
              </>
            ) : undefined
          }
        />

        {solutions.data && solutions.data.length > 0 && !canWrite && (
          <p id="create-permission" className="text-sm text-muted-foreground">
            You can read solutions but not create or import them. Contact your administrator to get
            access.
          </p>
        )}
        {solutions.isPending && <p role="status">Loading solutions...</p>}
        {solutions.isError && (
          <ErrorAlert>{errorMessage(solutions.error, "load solutions")}</ErrorAlert>
        )}
        {solutions.data?.length === 0 && (
          <EmptyState
            icon={<BrandIcon slot="empty" fallback={Layers} />}
            title="No solutions yet"
            description={
              canWrite
                ? "Create a solution or import one from an Aha! export to start."
                : "Solutions appear here once someone creates one. Contact your administrator to get access."
            }
            action={
              canWrite ? (
                <div className="flex flex-wrap justify-center gap-2">
                  <CreateSolutionDialog />
                  <AhaImportButton />
                </div>
              ) : undefined
            }
          />
        )}
        {solutions.data && solutions.data.length > 0 && (
          <Table aria-label="Solutions">
            <TableHeader>
              <TableRow>
                <TableHead>Name</TableHead>
                <TableHead>Tier</TableHead>
                <TableHead>Last updated</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {solutions.data.map((solution) => (
                <TableRow key={solution.id}>
                  <TableCell className="font-medium">
                    <Link
                      to="/solutions/$solutionId"
                      params={{ solutionId: solution.id }}
                      className="text-primary underline underline-offset-4"
                    >
                      {solution.name}
                    </Link>
                  </TableCell>
                  <TableCell>
                    {solution.tier_key ? tierLabel(solution.tier_key) : "(None)"}
                  </TableCell>
                  <TableCell>
                    <time dateTime={solution.updated_at} title={relativeTime(solution.updated_at)}>
                      {formatDateTime(solution.updated_at)}
                    </time>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </section>
    </AhaImportDialog>
  );
}
