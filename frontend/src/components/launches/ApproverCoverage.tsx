import { CheckCircle2, TriangleAlert } from "lucide-react";
import { ErrorAlert } from "@/components/solutions/shared";
import { StatusLabel } from "@/components/StatusLabel";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useBoard } from "@/hooks/useBoard";
import { errorMessage } from "@/lib/errors";
import { MEMBER_SEARCH_ID } from "@/lib/launches";

/**
 * Who can approve each asset the launch plans, and which assets no member of the launch can approve. The
 * API computes `covered`; an uncovered asset is flagged with a way to add a member. Only an owner or an
 * administrator can add one, so the shortcut is disabled for anyone else and points at the page's note.
 */
export function ApproverCoverage({
  launchId,
  canManage,
  managePermissionId,
}: {
  launchId: string;
  canManage: boolean;
  managePermissionId: string;
}) {
  const board = useBoard(launchId);
  const names = new Map(board.data?.columns.map((column) => [column.asset_key, column.name]));
  const coverage = board.data?.coverage ?? [];

  return (
    <section aria-labelledby="coverage-heading" className="space-y-3">
      <h2 id="coverage-heading" className="text-xl">
        Approver coverage
      </h2>
      <p className="text-sm text-muted-foreground">
        Each asset is approved by a member who holds one of the roles listed. An asset that no
        member can approve can&apos;t be approved in this launch.
      </p>
      {board.isPending && <p role="status">Loading approver coverage...</p>}
      {board.isError && (
        <ErrorAlert>{errorMessage(board.error, "load approver coverage")}</ErrorAlert>
      )}
      {board.data && coverage.length === 0 && (
        <p className="text-sm">No assets are planned yet, so nothing needs an approver.</p>
      )}
      {coverage.length > 0 && (
        <Table aria-label="Approver coverage">
          <TableHeader>
            <TableRow>
              <TableHead>Asset</TableHead>
              <TableHead>Who can approve</TableHead>
              <TableHead>Covered</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {coverage.map((entry) => {
              const name = names.get(entry.asset_key) ?? entry.asset_key;
              return (
                <TableRow key={entry.asset_key}>
                  <TableHead scope="row" className="align-top whitespace-normal">
                    {name}
                  </TableHead>
                  <TableCell className="align-top">
                    <div className="flex flex-wrap gap-1">
                      {entry.approver_roles.length === 0 && <span>(None)</span>}
                      {entry.approver_roles.map((role) => (
                        <Badge key={role.key} variant="outline">
                          {role.label}
                        </Badge>
                      ))}
                    </div>
                  </TableCell>
                  <TableCell className="align-top whitespace-normal">
                    {entry.covered ? (
                      <StatusLabel label="A member can approve" icon={CheckCircle2} />
                    ) : (
                      <div className="flex flex-wrap items-center gap-2">
                        <StatusLabel
                          label={`No member can approve ${name}`}
                          icon={TriangleAlert}
                          className="text-destructive"
                        />
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={!canManage}
                          aria-describedby={canManage ? undefined : managePermissionId}
                          aria-label={`Add member for ${name}`}
                          onClick={() => document.getElementById(MEMBER_SEARCH_ID)?.focus()}
                        >
                          Add member
                        </Button>
                      </div>
                    )}
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      )}
    </section>
  );
}
