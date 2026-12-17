import type { BoardColumn } from "@/api/types";
import { Badge } from "@/components/ui/badge";
import { useMe } from "@/hooks/useMe";
import { approverGroups } from "@/lib/approvers";
import { roleNames } from "@/lib/review";

/**
 * "Who approves what": the assets on the board grouped by the role that approves them, so a person can see
 * which ones are theirs to review. It is the board's columns turned around (`approver_roles` on each, as the API
 * sent them) and is shown to everyone. It starts closed since S46d: the grid's columns are already grouped by role
 * and the summary has a row for each. The roles the signed-in person holds (`me.role_info`) are marked "You";
 * an administrator holds no approver role, so nothing is marked for them. The list decides nothing: the backend
 * checks the role again on every decision.
 */
export function WhoApprovesWhat({ columns }: { columns: BoardColumn[] }) {
  const { data: me } = useMe();
  const groups = approverGroups(columns);
  if (groups.length === 0) return null;
  const mine = new Set((me?.role_info ?? []).map((role) => role.key));

  return (
    <details className="rounded-md border px-3 py-2 text-sm">
      <summary className="cursor-pointer font-medium">Who approves what</summary>
      <p className="mt-2 text-muted-foreground">
        A person who holds one of an asset&apos;s roles can approve it. Your own roles are marked.
      </p>
      <ul aria-label="Approver roles" className="mt-3 grid gap-4 sm:grid-cols-2">
        {groups.map(({ role, assets }) => (
          <li key={role.key} className="space-y-1">
            <p className="flex items-center gap-2 font-medium">
              {role.label}
              {mine.has(role.key) && <Badge variant="secondary">You</Badge>}
            </p>
            <ul aria-label={`Assets ${role.label} approves`} className="list-disc space-y-0.5 pl-5">
              {assets.map(({ column, alsoBy }) => (
                <li key={column.asset_key}>
                  {column.name}
                  {alsoBy.length > 0 && (
                    <span className="text-muted-foreground"> (also {roleNames(alsoBy)})</span>
                  )}
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
    </details>
  );
}
