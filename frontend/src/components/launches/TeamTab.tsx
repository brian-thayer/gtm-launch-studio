import { useRef, useState, type FormEvent } from "react";
import { UserMinus } from "lucide-react";
import type { LaunchAlias, LaunchDetail, LaunchMember, UserEntry } from "@/api/types";
import { ApproverCoverage } from "@/components/launches/ApproverCoverage";
import { UserCombobox } from "@/components/launches/UserCombobox";
import { ErrorAlert, FieldLabel } from "@/components/solutions/shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Select } from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useAddMember, useRemoveAlias, useRemoveMember } from "@/hooks/useLaunches";
import { errorMessage } from "@/lib/errors";
import { MEMBER_SEARCH_ID } from "@/lib/launches";

function RemoveMemberDialog({
  launchId,
  member,
  onClose,
  onRemoved,
  onCloseAutoFocus,
}: {
  launchId: string;
  member: LaunchMember | null;
  onClose: () => void;
  onRemoved: () => void;
  onCloseAutoFocus: (event: Event) => void;
}) {
  const remove = useRemoveMember(launchId);
  return (
    <Dialog
      open={member !== null}
      onOpenChange={(open) => {
        if (!open) {
          remove.reset();
          onClose();
        }
      }}
    >
      <DialogContent onCloseAutoFocus={onCloseAutoFocus}>
        <DialogHeader>
          <DialogTitle>Remove member?</DialogTitle>
          <DialogDescription>
            {member?.display_name ?? "This person"} leaves the team of this launch. They can still
            open it and work on its solutions. What they already wrote stays in the solutions.
          </DialogDescription>
        </DialogHeader>
        {remove.isError && <ErrorAlert>{errorMessage(remove.error, "remove member")}</ErrorAlert>}
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline">Cancel</Button>
          </DialogClose>
          <Button
            variant="destructive"
            disabled={remove.isPending}
            onClick={() => member && remove.mutate(member.id, { onSuccess: onRemoved })}
          >
            {remove.isPending ? "Removing member..." : "Remove member"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function AddMemberForm({
  launchId,
  members,
  disabled,
  permissionId,
}: {
  launchId: string;
  members: LaunchMember[];
  disabled: boolean;
  permissionId: string;
}) {
  const add = useAddMember(launchId);
  const [picked, setPicked] = useState<UserEntry | null>(null);
  const [role, setRole] = useState<"owner" | "member">("member");
  // Changing the key empties the combobox's own text once a person is added.
  const [pickerKey, setPickerKey] = useState(0);
  const [added, setAdded] = useState<string | null>(null);
  const noPermission = disabled ? permissionId : undefined;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!picked) return;
    add.mutate(
      { userId: picked.id, role },
      {
        onSuccess: () => {
          setAdded(`${picked.display_name} added`);
          setPicked(null);
          setRole("member");
          setPickerKey((key) => key + 1);
        },
      },
    );
  };

  return (
    <form onSubmit={submit} className="space-y-3" aria-labelledby="add-member-heading">
      <h3 id="add-member-heading" className="text-base font-medium">
        Add member
      </h3>
      <div className="flex flex-wrap items-end gap-3">
        <div className="w-72 space-y-1">
          <FieldLabel htmlFor={MEMBER_SEARCH_ID}>Select a person</FieldLabel>
          <UserCombobox
            key={pickerKey}
            id={MEMBER_SEARCH_ID}
            value={picked}
            onChange={(user) => {
              setPicked(user);
              setAdded(null);
            }}
            excludeIds={members.map((member) => member.id)}
            disabled={disabled}
            describedBy={noPermission}
          />
        </div>
        <div className="w-40 space-y-1">
          <FieldLabel htmlFor="member-role">Role in this launch</FieldLabel>
          <Select
            id="member-role"
            value={role}
            onChange={(event) => setRole(event.target.value === "owner" ? "owner" : "member")}
            disabled={disabled}
            aria-describedby={noPermission}
          >
            <option value="member">Member</option>
            <option value="owner">Owner</option>
          </Select>
        </div>
        <Button
          type="submit"
          disabled={disabled || add.isPending || !picked}
          aria-describedby={noPermission}
        >
          {add.isPending ? "Adding member..." : "Add member"}
        </Button>
      </div>
      {add.isError && <ErrorAlert>{errorMessage(add.error, "add member")}</ErrorAlert>}
      {added && (
        <p role="status" className="text-sm">
          {added}
        </p>
      )}
    </form>
  );
}

function AliasList({
  launchId,
  aliases,
  disabled,
  permissionId,
}: {
  launchId: string;
  aliases: LaunchAlias[];
  disabled: boolean;
  permissionId: string;
}) {
  const remove = useRemoveAlias(launchId);
  return (
    <section aria-labelledby="aliases-heading" className="space-y-3">
      <h2 id="aliases-heading" className="text-xl">
        Aha! launch names
      </h2>
      <p className="text-sm text-muted-foreground">
        The names this launch has in Aha! exports. An import maps a row with one of these names to
        this launch.
      </p>
      {aliases.length === 0 ? (
        <p className="text-sm">No Aha! launch names yet</p>
      ) : (
        <ul className="space-y-2" aria-label="Aha! launch names">
          {aliases.map((alias) => (
            <li key={alias.id} className="flex items-center gap-3 text-sm">
              <span className="font-medium">{alias.aha_value}</span>
              <Button
                size="sm"
                variant="outline"
                aria-label={`Remove Aha! launch name ${alias.aha_value}`}
                disabled={disabled || remove.isPending}
                aria-describedby={disabled ? permissionId : undefined}
                onClick={() => remove.mutate(alias.id)}
              >
                Remove
              </Button>
            </li>
          ))}
        </ul>
      )}
      {remove.isError && (
        <ErrorAlert>{errorMessage(remove.error, "remove Aha! launch name")}</ErrorAlert>
      )}
      {remove.isSuccess && (
        <p role="status" className="text-sm">
          Aha! launch name removed
        </p>
      )}
    </section>
  );
}

/**
 * Who is in a launch, whether someone in it can approve each asset, and the Aha! names it answers to. The
 * people and the names are changed by the launch's owner or an
 * administrator (`canManage`, presentation only: the backend checks it again). The people come from the
 * launch's detail; the picker searches the directory.
 */
export function TeamTab({
  detail,
  canManage,
  managePermissionId,
}: {
  detail: LaunchDetail;
  canManage: boolean;
  /** The id of the page's note about who can manage the launch. */
  managePermissionId: string;
}) {
  const { launch, members, aliases } = detail;
  const [removing, setRemoving] = useState<LaunchMember | null>(null);
  // Said after a removal, because the row is gone and the dialog is closed.
  const [removed, setRemoved] = useState<string | null>(null);
  const opener = useRef<HTMLElement | null>(null);

  // The remove dialog is shared by every row and has no trigger of its own: focus goes back to the button that
  // opened it, or to the Members heading when that row is gone.
  const restoreFocus = (event: Event) => {
    event.preventDefault();
    (opener.current?.isConnected
      ? opener.current
      : document.getElementById("members-heading")
    )?.focus();
  };

  return (
    <div className="space-y-8">
      <section aria-labelledby="members-heading" className="space-y-3">
        <h2 id="members-heading" tabIndex={-1} className="text-xl outline-none">
          Members
        </h2>
        <p role="status" className="text-sm">
          {removed}
        </p>
        <Table aria-label="Members">
          <TableHeader>
            <TableRow>
              <TableHead>Name</TableHead>
              <TableHead>Roles</TableHead>
              <TableHead>
                <span className="sr-only">Actions</span>
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {members.map((member) => (
              <TableRow key={member.id}>
                <TableCell className="font-medium">
                  {member.display_name}
                  {member.role === "owner" && (
                    <Badge variant="secondary" className="ml-2">
                      Owner
                    </Badge>
                  )}
                </TableCell>
                <TableCell>
                  <div className="flex flex-wrap gap-1">
                    {member.role_labels.map((label) => (
                      <Badge key={label} variant="outline">
                        {label}
                      </Badge>
                    ))}
                  </div>
                </TableCell>
                <TableCell>
                  <Button
                    variant="ghost"
                    size="icon-sm"
                    aria-label={`Remove member ${member.display_name}`}
                    disabled={!canManage}
                    aria-describedby={canManage ? undefined : managePermissionId}
                    onClick={(event) => {
                      opener.current = event.currentTarget;
                      setRemoved(null);
                      setRemoving(member);
                    }}
                  >
                    <UserMinus aria-hidden />
                  </Button>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </section>

      <AddMemberForm
        launchId={launch.id}
        members={members}
        disabled={!canManage}
        permissionId={managePermissionId}
      />
      <ApproverCoverage
        launchId={launch.id}
        canManage={canManage}
        managePermissionId={managePermissionId}
      />
      <AliasList
        launchId={launch.id}
        aliases={aliases}
        disabled={!canManage}
        permissionId={managePermissionId}
      />

      <RemoveMemberDialog
        launchId={launch.id}
        member={removing}
        onClose={() => setRemoving(null)}
        onRemoved={() => {
          setRemoved("Member removed");
          setRemoving(null);
        }}
        onCloseAutoFocus={restoreFocus}
      />
    </div>
  );
}
