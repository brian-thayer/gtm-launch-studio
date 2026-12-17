import { describe, expect, it } from "vitest";
import type { BoardColumn, RoleRef } from "@/api/types";
import {
  boardSearch,
  cellByline,
  cellChip,
  CELL_STATUS,
  DEFERRED_STATUS,
  groupColumnsByApprover,
  groupRowsByTier,
  NO_TIER_LABEL,
  NOT_DEFINED_LABEL,
} from "@/lib/board";
import { cellName } from "@/lib/cellName";
import { forgetBoardSearches, recalledBoardSearch, rememberBoardSearch } from "@/lib/boardFilters";
import { boardCell, boardColumns, boardRow, priyaMe, tierSummaries } from "@/test/fixtures";

const PMM: RoleRef = { key: "pmm", label: "Product marketing" };
const ENABLEMENT: RoleRef = { key: "enablement", label: "Enablement" };
const [brief, datasheet, battlecard, webinar] = boardColumns as [
  BoardColumn,
  BoardColumn,
  BoardColumn,
  BoardColumn,
];

describe("boardSearch", () => {
  it("keeps a status, a severity, the review filter and a search text it knows", () => {
    expect(
      boardSearch({ status: "needs_update", severity: "major", mine: true, q: "alpha" }),
    ).toEqual({ status: "needs_update", severity: "major", mine: true, q: "alpha" });
  });

  it("accepts Deferred as a status, which is not one of the API's", () => {
    expect(boardSearch({ status: "deferred" }).status).toBe("deferred");
  });

  it("drops a value it does not know, so a hand-edited address means no filter", () => {
    expect(boardSearch({ status: "bogus", severity: "huge", mine: "maybe", q: { x: 1 } })).toEqual({
      status: undefined,
      severity: undefined,
      mine: undefined,
      q: undefined,
    });
    expect(boardSearch({})).toEqual({
      status: undefined,
      severity: undefined,
      mine: undefined,
      q: undefined,
    });
  });

  it("reads the review filter only when it is on", () => {
    expect(boardSearch({ mine: false }).mine).toBeUndefined();
    expect(boardSearch({ mine: "true" }).mine).toBeUndefined();
    expect(boardSearch({ mine: true }).mine).toBe(true);
  });

  it("reads a search the router parsed as a number, and drops an empty one", () => {
    expect(boardSearch({ q: 2027 }).q).toBe("2027");
    expect(boardSearch({ q: "" }).q).toBeUndefined();
    // The text is not trimmed here: a space is part of what a person typed.
    expect(boardSearch({ q: " alpha " }).q).toBe(" alpha ");
  });
});

describe("groupColumnsByApprover", () => {
  it("groups by the first approver role, in the order roles first appear, keeping the API's order inside", () => {
    const groups = groupColumnsByApprover([brief, battlecard, datasheet]);

    expect(groups.map((group) => [group.label, group.columns.map((c) => c.asset_key)])).toEqual([
      ["Product marketing", ["brief", "datasheet"]],
      ["Operations", ["battlecard"]],
    ]);
    expect(groups[0]!.role).toEqual(PMM);
  });

  it("puts an asset two roles share under the first of them only", () => {
    const groups = groupColumnsByApprover([datasheet]);
    expect(datasheet.approver_roles).toEqual([PMM, ENABLEMENT]);
    expect(groups).toHaveLength(1);
    expect(groups[0]!.label).toBe("Product marketing");
  });

  it("puts a column nobody approves in a last group of its own", () => {
    const groups = groupColumnsByApprover([webinar, brief]);

    expect(groups.map((group) => group.label)).toEqual(["Product marketing", NOT_DEFINED_LABEL]);
    expect(groups[1]!.role).toBeNull();
    expect(groups[1]!.columns).toEqual([webinar]);
  });

  it("has no group for no column, and no last group when every column has an approver", () => {
    expect(groupColumnsByApprover([])).toEqual([]);
    expect(groupColumnsByApprover([brief]).some((group) => group.role === null)).toBe(false);
  });
});

describe("groupRowsByTier", () => {
  const big = boardRow("a", "Alpha", { tier_key: "tier_big", tier_label: "Big launch" });
  const big2 = boardRow("b", "Bravo", { tier_key: "tier_big", tier_label: "Big launch" });
  const small = boardRow("c", "Charlie", { tier_key: "tier_small", tier_label: "Small launch" });
  const none = boardRow("d", "Delta", { tier_key: null, tier_label: null });

  it("follows the API's by_tier order (the catalog's, no tier last) whatever the order of the rows", () => {
    const rows = [none, small, big, big2];
    const groups = groupRowsByTier(rows, tierSummaries(rows, []));

    expect(groups.map((group) => [group.label, group.rows.map((row) => row.name)])).toEqual([
      ["Big launch", ["Alpha", "Bravo"]],
      ["Small launch", ["Charlie"]],
      [NO_TIER_LABEL, ["Delta"]],
    ]);
    expect(groups.map((group) => group.key)).toEqual(["tier_big", "tier_small", null]);
  });

  it("leaves out a tier that has no row left after a filter", () => {
    const summaries = tierSummaries([big, small, none], []);
    expect(groupRowsByTier([small], summaries).map((group) => group.label)).toEqual([
      "Small launch",
    ]);
    expect(groupRowsByTier([], summaries)).toEqual([]);
  });

  it("reads a row whose tier the catalog has dropped as no tier, as the API counts it", () => {
    // A row with a key but no label is a tier the catalog no longer has.
    const lost = boardRow("e", "Echo", { tier_key: "tier_gone", tier_label: null });
    const groups = groupRowsByTier([lost, big], tierSummaries([lost, big], []));

    expect(groups.map((group) => group.label)).toEqual(["Big launch", NO_TIER_LABEL]);
    expect(groups[1]!.rows).toEqual([lost]);
  });
});

describe("cellChip", () => {
  it("gives a cell its status's icon, tint and spin", () => {
    const drafting = cellChip(boardCell("s", "brief", "drafting"));
    expect(drafting.icon).toBe(CELL_STATUS.drafting.icon);
    expect(drafting.chipClass).toBe(CELL_STATUS.drafting.chipClass);
    expect(drafting.spin).toBe(true);
    expect(cellChip(boardCell("s", "brief", "approved")).spin).toBe(false);
  });

  it("gives a stale draft that is deferred the pause on the muted tint, and no spin", () => {
    const deferred = cellChip(boardCell("s", "brief", "needs_update", { deferred: true }));
    expect(deferred.icon).toBe(DEFERRED_STATUS.icon);
    expect(deferred.chipClass).toBe(DEFERRED_STATUS.chipClass);
    expect(deferred.spin).toBe(false);
    // The same status that isn't deferred keeps its own look.
    expect(cellChip(boardCell("s", "brief", "needs_update")).icon).toBe(
      CELL_STATUS.needs_update.icon,
    );
  });
});

describe("cellByline", () => {
  const priya = { id: priyaMe.id, display_name: priyaMe.display_name };
  const ago = new Date(Date.now() - 5 * 60_000).toISOString();

  it("names who drafted a draft nobody has decided on, and when", () => {
    expect(cellByline(boardCell("s", "brief", "ready_for_review", { drafted_at: ago }))).toBe(
      "Drafted by Priya Marketing, 5 minutes ago",
    );
  });

  it("names the reviewer of an approved draft or one sent back", () => {
    expect(
      cellByline(boardCell("s", "brief", "approved", { reviewed_by: priya, reviewed_at: ago })),
    ).toBe("Approved by Priya Marketing, 5 minutes ago");
    expect(
      cellByline(
        boardCell("s", "brief", "changes_requested", { reviewed_by: priya, reviewed_at: ago }),
      ),
    ).toBe("Changes requested by Priya Marketing, 5 minutes ago");
  });

  it("names who changed what a stale draft was written from", () => {
    expect(
      cellByline(
        boardCell("s", "brief", "needs_update", { last_change_by: priya, stale_since: ago }),
      ),
    ).toBe("Changed by Priya Marketing, 5 minutes ago");
  });

  it("is null for a cell with no draft", () => {
    expect(cellByline(boardCell("s", "brief", "to_draft"))).toBeNull();
  });
});

describe("cellName", () => {
  it("joins the asset, its file, the status and who and when, and who approves it", () => {
    const cell = boardCell("s", "brief", "ready_for_review");
    expect(cellName(cell, brief)).toMatch(
      /^Brief\. Markdown \(\.md\)\. Ready for review, by Priya Marketing, .+\. Approved by Product marketing\.$/,
    );
  });

  it("adds that the person can review it, and names both roles of a shared asset", () => {
    const cell = boardCell("s", "datasheet", "to_draft", { can_review: true });
    expect(cellName(cell, datasheet)).toBe(
      "Datasheet. PDF (.pdf). To draft. Approved by Product marketing or Enablement. You can review it.",
    );
  });

  it("leaves out what an asset type that is not defined has not got", () => {
    expect(cellName(boardCell("s", "webinar", "not_available"), webinar)).toBe(
      "Webinar. Not available.",
    );
  });
});

describe("rememberBoardSearch and recalledBoardSearch", () => {
  it("brings a launch's filters back, and forgets them when none is on", () => {
    expect(recalledBoardSearch("launch-1")).toEqual({});

    rememberBoardSearch("launch-1", { status: "approved", q: "alpha" });
    expect(recalledBoardSearch("launch-1")).toMatchObject({ status: "approved", q: "alpha" });
    // Another launch has its own.
    expect(recalledBoardSearch("launch-2")).toEqual({});

    rememberBoardSearch("launch-1", {});
    expect(recalledBoardSearch("launch-1")).toEqual({});
  });

  it("forgets every launch's filters for the next person to sign in", () => {
    rememberBoardSearch("launch-1", { status: "approved" });
    rememberBoardSearch("launch-2", { mine: true });

    forgetBoardSearches();

    expect(recalledBoardSearch("launch-1")).toEqual({});
    expect(recalledBoardSearch("launch-2")).toEqual({});
  });
});
