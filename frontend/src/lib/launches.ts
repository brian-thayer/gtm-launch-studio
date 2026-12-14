import type { LaunchMember, Me } from "@/api/types";
import { can } from "@/hooks/useMe";

/**
 * Whether to show the owner-only controls of a launch: the person is an owner of it, or an administrator
 * (`user:admin`, which only the admin role has). It mirrors the backend's `can_manage` and is presentation
 * only: every request is checked again by the service, and a 403 shows as the action's error.
 */
/** The id of the Add member field on the Team tab, which a flagged asset in the coverage panel moves focus to. */
export const MEMBER_SEARCH_ID = "member-search";

export function canManageLaunch(me: Me | null | undefined, members: LaunchMember[]): boolean {
  if (!me) return false;
  return can(me, "user:admin") || members.some((m) => m.id === me.id && m.role === "owner");
}
