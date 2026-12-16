import { describe, expect, it } from "vitest";
import { cellDescription, cellFilter, cellIcon, CELL_STATUS, leavesOutDeferred } from "@/lib/board";
import { cellText, freshnessBadge, staleDetail } from "@/lib/freshness";
import { boardCell, priyaMe } from "@/test/fixtures";

const stale = (overrides = {}) =>
  boardCell("s1", "brief", "needs_update", { severity: "minor", ...overrides });
const priya = { id: priyaMe.id, display_name: priyaMe.display_name };

describe("cellText", () => {
  it("adds the severity to a stale draft, whether or not it was approved", () => {
    expect(cellText(stale())).toBe("Needs update · Minor");
    expect(cellText(boardCell("s1", "brief", "approved_needs_update", { severity: "major" }))).toBe(
      "Approved, needs update · Major",
    );
  });

  it("says Deferred, with the severity, for a stale draft a person chose to wait on", () => {
    expect(cellText(stale({ deferred: true, severity: "moderate" }))).toBe("Deferred · Moderate");
  });

  it("leaves every other status as the API's label, even one that carries a severity", () => {
    expect(cellText(boardCell("s1", "brief", "ready_for_review"))).toBe("Ready for review");
    // A draft with changes requested stays that status when it goes stale (S37), and a job in flight wins.
    expect(cellText(boardCell("s1", "brief", "changes_requested", { severity: "major" }))).toBe(
      "Changes requested",
    );
    expect(cellText(boardCell("s1", "brief", "drafting", { severity: "minor" }))).toBe("Drafting");
  });
});

describe("cellDescription and cellIcon for a stale cell", () => {
  it("names the severity, the deferral and who changed what it was written from", () => {
    const description = cellDescription(
      stale({
        severity: "major",
        deferred: true,
        last_change_by: priya,
        stale_since: new Date(Date.now() - 5 * 60_000).toISOString(),
      }),
    );
    expect(description).toBe(
      "Needs update, major, deferred, changed by Priya Marketing, 5 minutes ago",
    );
  });

  it("says only that it changed when nobody is known (a tier change)", () => {
    const since = new Date(Date.now() - 2 * 3_600_000).toISOString();
    expect(cellDescription(stale({ stale_since: since }))).toBe(
      "Needs update, minor, changed, 2 hours ago",
    );
    expect(staleDetail(boardCell("s1", "brief", "approved"))).toEqual([]);
  });

  it("gives a deferred draft the pause icon and every other cell its status's", () => {
    expect(cellIcon(stale({ deferred: true })).icon).not.toBe(CELL_STATUS.needs_update.icon);
    expect(cellIcon(stale())).toBe(CELL_STATUS.needs_update);
    expect(cellIcon(boardCell("s1", "brief", "approved"))).toBe(CELL_STATUS.approved);
  });
});

describe("freshnessBadge", () => {
  const summary = {
    stale: true,
    severity: "moderate",
    changed_count: 2,
    cited_total: 4,
    deferred: false,
  } as const;

  it("is empty for a draft that is up to date", () => {
    expect(freshnessBadge({ ...summary, stale: false, severity: null })).toBeNull();
  });

  it("says needs update, or that the update is deferred, with the severity", () => {
    expect(freshnessBadge(summary)).toBe("Needs update · Moderate");
    expect(freshnessBadge({ ...summary, deferred: true })).toBe("Update deferred · Moderate");
  });
});

describe("cellFilter", () => {
  const cells = {
    ready: boardCell("s1", "brief", "ready_for_review"),
    minor: stale(),
    major: boardCell("s1", "brief", "approved_needs_update", { severity: "major" }),
    waiting: stale({ deferred: true, severity: "moderate" }),
    waitingMajor: boardCell("s1", "brief", "approved_needs_update", {
      severity: "major",
      deferred: true,
    }),
  };
  const pass = (
    filter: Parameters<typeof cellFilter>[0],
    severity: Parameters<typeof cellFilter>[1],
  ) =>
    Object.entries(cells)
      .filter(([, cell]) => cellFilter(filter, severity)?.(cell))
      .map(([name]) => name);

  it("is off when neither filter is on", () => {
    expect(cellFilter(null, null)).toBeNull();
  });

  it("matches a status exactly, but leaves a deferred draft out of a stale status", () => {
    expect(pass("ready_for_review", null)).toEqual(["ready"]);
    expect(pass("needs_update", null)).toEqual(["minor"]);
    expect(pass("approved_needs_update", null)).toEqual(["major"]);
  });

  it("finds the deferred drafts under Deferred, whatever their status", () => {
    expect(pass("deferred", null)).toEqual(["waiting", "waitingMajor"]);
  });

  it("reads a severity on its own as the work to do, and narrows a status with it", () => {
    expect(pass(null, "major")).toEqual(["major"]);
    expect(pass(null, "moderate")).toEqual([]);
    expect(pass("deferred", "major")).toEqual(["waitingMajor"]);
    expect(pass("needs_update", "major")).toEqual([]);
  });
});

describe("leavesOutDeferred", () => {
  it("is true for a stale status or a severity alone, and false for everything else", () => {
    expect(leavesOutDeferred("needs_update", null)).toBe(true);
    expect(leavesOutDeferred("approved_needs_update", "major")).toBe(true);
    expect(leavesOutDeferred(null, "minor")).toBe(true);
    expect(leavesOutDeferred("deferred", "minor")).toBe(false);
    expect(leavesOutDeferred("ready_for_review", null)).toBe(false);
    expect(leavesOutDeferred(null, null)).toBe(false);
  });
});
