import { isApiError } from "@/api/client";
import type { LaunchPreviewGroup, LaunchPreviewRow } from "@/api/types";

/** Where a launch group's rows go, as the wizard holds it. The API's own shape is `ApiTarget`. */
export type GroupTarget =
  { kind: "launch"; launchId: string } | { kind: "create"; name: string } | { kind: "skip" };

type ApiTarget = LaunchPreviewGroup["default_target"];

export const SKIP: GroupTarget = { kind: "skip" };

/** The name a group is shown under: its Aha! value, or "(None)" for the rows that name no launch. */
export const groupName = (group: LaunchPreviewGroup) => group.aha_value.trim() || "(None)";

export function targetFromApi(target: ApiTarget): GroupTarget {
  if (target === "skip") return SKIP;
  if ("launch_id" in target) return { kind: "launch", launchId: target.launch_id };
  return { kind: "create", name: target.create.name };
}

export function targetToApi(target: GroupTarget): ApiTarget {
  if (target.kind === "skip") return "skip";
  if (target.kind === "launch") return { launch_id: target.launchId };
  return { create: { name: target.name } };
}

/** The value of the group's select: `skip`, `create` or `launch:<id>`. */
export function targetValue(target: GroupTarget): string {
  return target.kind === "launch" ? `launch:${target.launchId}` : target.kind;
}

/** The other way round. "Create launch" is named from the group's own Aha! value. */
export function targetFromValue(value: string, group: LaunchPreviewGroup): GroupTarget {
  if (value.startsWith("launch:"))
    return { kind: "launch", launchId: value.slice("launch:".length) };
  return value === "create" ? { kind: "create", name: group.aha_value.trim() } : SKIP;
}

const sameTarget = (a: GroupTarget, b: GroupTarget) => targetValue(a) === targetValue(b);

/**
 * Whether a row's solution would leave the launch it is in (or leave no launch) for `target`. The API answers
 * `moves` only for the group's default target, so after a different choice in the match step the same rule is
 * read here from the row's current launch. Presentation only: the import decides again, and a move the
 * person did not confirm is skipped with its reason.
 */
export function rowMoves(
  row: LaunchPreviewRow,
  target: GroupTarget,
  group: LaunchPreviewGroup,
): boolean {
  if (sameTarget(target, targetFromApi(group.default_target))) return row.moves;
  if (row.solution_id === null || target.kind === "skip") return false;
  return target.kind === "create" || target.launchId !== row.current_launch_id;
}

/**
 * The text of the 422 an export gets when its sheet lacks a required column (`missing_required` is in the body,
 * which the generated client leaves untyped). `null` for any other error.
 */
export function missingColumnsMessage(error: unknown): string | null {
  if (!isApiError(error) || error.status !== 422) return null;
  if (typeof error.body !== "object" || error.body === null) return null;
  const { missing_required } = error.body as { missing_required?: unknown };
  if (!Array.isArray(missing_required)) return null;
  const names = missing_required.filter((name): name is string => typeof name === "string");
  if (names.length === 0) return null;
  return `This export has no ${names.join(" or ")} column. Add ${
    names.length > 1 ? "both columns" : "it"
  } to the Aha! export, then select the file again.`;
}

/** "{n}% of the text changed" from the API's `change_ratio` (0 to 1). The UI never turns it into a severity. */
export function percentChanged(ratio: number): string {
  const percent = Math.round(ratio * 100);
  return percent < 1 ? "Less than 1% of the text changed" : `${percent}% of the text changed`;
}

/**
 * What the person chose for one launch group in the match step. `pending` is the API's `needs_choice` for a
 * near match (a name spelled slightly differently from an existing launch): it has no default, so it stays
 * pending until the person picks the existing launch, a new launch or skip (ADR-0011).
 */
export interface GroupChoice {
  target: GroupTarget;
  saveAlias: boolean;
  pending: boolean;
}

/** A group's first choice, from the API's default target. */
export function initialChoice(group: LaunchPreviewGroup): GroupChoice {
  return {
    target: targetFromApi(group.default_target),
    saveAlias: false,
    pending: group.needs_choice,
  };
}

/** The value of a group's select while it has no choice yet. */
export const NO_CHOICE = "";

/** The ticks the person changed on one row. A row never touched has none of them (see `resolveRow`). */
export interface RowChoice {
  include?: boolean;
  applyTier?: boolean;
  confirmMove?: boolean;
}

export interface ResolvedRow {
  /** Ticked, in a group that isn't skipped, and not blocked. */
  include: boolean;
  applyTier: boolean;
  moves: boolean;
  confirmMove: boolean;
  /** Included, and not a move left unconfirmed: what the import will do with it (the API decides again). */
  imports: boolean;
}

/**
 * One row's ticks with their defaults. Every row the API doesn't block starts ticked. A tier and a move start
 * unticked, because each changes something the file didn't ask for: the person has to say yes.
 */
export function resolveRow(
  row: LaunchPreviewRow,
  group: LaunchPreviewGroup,
  target: GroupTarget,
  choice: RowChoice = {},
): ResolvedRow {
  const include = target.kind !== "skip" && !row.blocked_reason && (choice.include ?? true);
  const moves = include && rowMoves(row, target, group);
  const confirmMove = moves && (choice.confirmMove ?? false);
  return {
    include,
    applyTier: include && row.tier_hint !== null && (choice.applyTier ?? false),
    moves,
    confirmMove,
    imports: include && (!moves || confirmMove),
  };
}
