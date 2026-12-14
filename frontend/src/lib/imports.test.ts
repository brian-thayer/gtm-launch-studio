import { describe, expect, it } from "vitest";
import { ApiError } from "@/api/client";
import {
  missingColumnsMessage,
  percentChanged,
  resolveRow,
  rowMoves,
  targetFromApi,
  targetFromValue,
  targetToApi,
  targetValue,
} from "@/lib/imports";
import {
  launchFixture,
  launchPreview,
  missingColumnsBody,
  otherLaunchFixture,
} from "@/test/fixtures";

const [r1, , , , , r2] = launchPreview.groups;
const rows = launchPreview.rows;

describe("targets", () => {
  it("round-trips the API's three shapes", () => {
    for (const api of [{ launch_id: "x" }, { create: { name: "New" } }, "skip"] as const) {
      expect(targetToApi(targetFromApi(api))).toEqual(api);
    }
  });

  it("reads a select's value, naming a new launch from the group's own Aha! value", () => {
    const group = launchPreview.groups[1]!;
    expect(targetFromValue("create", { ...group, aha_value: "  R1 2027 " })).toEqual({
      kind: "create",
      name: "R1 2027",
    });
    expect(targetFromValue("launch:abc", group)).toEqual({ kind: "launch", launchId: "abc" });
    expect(targetFromValue("skip", group)).toEqual({ kind: "skip" });
    expect(targetValue({ kind: "launch", launchId: "abc" })).toBe("launch:abc");
  });
});

describe("missingColumnsMessage", () => {
  const unprocessable = (body: unknown) => new ApiError(422, body);

  it("names both columns", () => {
    expect(missingColumnsMessage(unprocessable(missingColumnsBody))).toBe(
      "This export has no Solution ID or Solution reference # column. Add both columns to the Aha! export, then select the file again.",
    );
  });

  it("names the one that is missing", () => {
    expect(missingColumnsMessage(unprocessable({ missing_required: ["Solution ID"] }))).toBe(
      "This export has no Solution ID column. Add it to the Aha! export, then select the file again.",
    );
  });

  it("is null for any other error", () => {
    expect(missingColumnsMessage(unprocessable({ detail: "bad file" }))).toBeNull();
    expect(missingColumnsMessage(unprocessable({ missing_required: [] }))).toBeNull();
    expect(missingColumnsMessage(unprocessable(null))).toBeNull();
    expect(missingColumnsMessage(new ApiError(500, missingColumnsBody))).toBeNull();
    expect(missingColumnsMessage(new Error("network"))).toBeNull();
  });
});

describe("percentChanged", () => {
  it("is the API's ratio as a percentage, never a severity", () => {
    expect(percentChanged(0.38)).toBe("38% of the text changed");
    expect(percentChanged(1)).toBe("100% of the text changed");
    expect(percentChanged(0.004)).toBe("Less than 1% of the text changed");
  });
});

describe("rowMoves", () => {
  const bulk = rows[7]!; // in R1.2027; its group's default is R2.2027, and the API says it moves
  const scheduled = rows[1]!; // in R1.2027, in the R1.2027 group
  const toLaunch = (launchId: string) => ({ kind: "launch" as const, launchId });

  it("uses the API's answer for the group's default target", () => {
    expect(rowMoves(bulk, toLaunch(otherLaunchFixture.id), r2!)).toBe(true);
    expect(rowMoves(scheduled, toLaunch(launchFixture.id), r1!)).toBe(false);
  });

  it("reads the row's current launch when another target was chosen", () => {
    expect(rowMoves(bulk, toLaunch(launchFixture.id), r2!)).toBe(false);
    expect(rowMoves(scheduled, toLaunch(otherLaunchFixture.id), r1!)).toBe(true);
    expect(rowMoves(scheduled, { kind: "create", name: "New" }, r1!)).toBe(true);
  });

  it("never moves a new row or a skipped one", () => {
    expect(rowMoves(rows[0]!, toLaunch(otherLaunchFixture.id), r1!)).toBe(false);
    expect(rowMoves(scheduled, { kind: "skip" }, r1!)).toBe(false);
  });
});

describe("resolveRow", () => {
  const target = { kind: "launch" as const, launchId: launchFixture.id };

  it("ticks a row that isn't blocked, and leaves a tier and a move unticked", () => {
    const guided = resolveRow(rows[0]!, r1!, target);
    expect(guided).toMatchObject({ include: true, applyTier: false, moves: false, imports: true });
  });

  it("can't tick a blocked row, whatever was chosen", () => {
    expect(resolveRow(rows[6]!, r1!, target, { include: true }).include).toBe(false);
    expect(resolveRow(rows[8]!, r1!, target, { include: true }).imports).toBe(false);
  });

  it("imports nothing into a skipped group", () => {
    expect(resolveRow(rows[0]!, r1!, { kind: "skip" }).imports).toBe(false);
  });

  it("applies a tier only to a row that has a hint and is ticked", () => {
    expect(resolveRow(rows[0]!, r1!, target, { applyTier: true }).applyTier).toBe(true);
    expect(resolveRow(rows[2]!, r1!, target, { applyTier: true }).applyTier).toBe(false); // no hint
    expect(resolveRow(rows[0]!, r1!, target, { include: false, applyTier: true }).applyTier).toBe(
      false,
    );
  });

  it("holds back a move that wasn't confirmed", () => {
    const to = { kind: "launch" as const, launchId: otherLaunchFixture.id };
    const unconfirmed = resolveRow(rows[7]!, r2!, to);
    expect(unconfirmed).toMatchObject({ include: true, moves: true, imports: false });
    expect(resolveRow(rows[7]!, r2!, to, { confirmMove: true }).imports).toBe(true);
  });
});
