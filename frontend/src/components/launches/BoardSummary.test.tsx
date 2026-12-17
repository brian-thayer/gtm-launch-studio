import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Board } from "@/api/types";
import {
  boardCell,
  launchBoard,
  launchFixture,
  peytonMe,
  readinessOf,
  withCells,
} from "@/test/fixtures";
import { launchWorld } from "@/test/handlers";
import { ALPHA_ONE, ALPHA_TWO, board, openBoard, shownRows } from "@/test/boardPage";

const worldOf = (data: Board) => launchWorld({ boards: { [launchFixture.id]: data } });

/** The numbers of a summary table's rows: the row's name, then each cell's text. */
const rowsOf = (table: HTMLElement) =>
  within(table)
    .getAllByRole("row")
    .slice(1)
    .map((row) => [
      within(row).getByRole("rowheader").textContent,
      ...within(row)
        .getAllByRole("cell")
        .map((cell) => cell.textContent),
    ]);

describe("BoardSummary: where the launch stands", () => {
  it("is a disclosure that is open at the top of the tab", async () => {
    openBoard();
    const table = await board();

    const summary = screen.getByText("Launch summary").closest("details")!;
    expect(summary).toHaveAttribute("open");
    // It comes before the grid.
    expect(summary.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("shows the API's headline and a count for each status it lists", async () => {
    openBoard();
    await board();

    const stands = screen.getByRole("region", { name: "Where the launch stands" });
    expect(within(stands).getByText("0/6 assets done")).toBeInTheDocument();
    const statuses = within(within(stands).getByRole("list", { name: "Assets by status" }));
    // Every status with cells, as text beside its icon; "not available" is not plannable and is left out.
    expect(statuses.getAllByRole("listitem").map((item) => item.textContent)).toEqual([
      "To draft: 2",
      "Drafting: 1",
      "Draft failed: 1",
      "Ready for review: 2",
    ]);
  });

  it("gives each tier its solutions and its done count, from the API's by_tier", async () => {
    openBoard();
    await board();

    const tiers = screen.getByRole("table", { name: "Progress by tier" });
    // The bar is decoration, so a row is the tier, its solutions and "done/plannable".
    expect(rowsOf(tiers).map(([tier, solutions, done]) => [tier, solutions, done])).toEqual([
      ["Big launch", "1", "0/3"],
      ["Small launch", "1", "0/2"],
      ["No tier set", "1", "0/1"],
    ]);
  });

  it("shows the API's numbers as they come, and does no arithmetic of its own", async () => {
    // A by_tier that doesn't match the cells at all: the page still shows what it was sent.
    const skewed: Board = {
      ...launchBoard,
      by_tier: launchBoard.by_tier.map((tier, index) => ({
        ...tier,
        solutions: tier.solutions + 10 * (index + 1),
        readiness: { ...tier.readiness, done: 7, plannable: 9 },
      })),
    };
    openBoard({ world: worldOf(skewed) });
    await board();

    const tiers = screen.getByRole("table", { name: "Progress by tier" });
    expect(rowsOf(tiers).map(([tier, solutions, done]) => [tier, solutions, done])).toEqual([
      ["Big launch", "11", "7/9"],
      ["Small launch", "21", "7/9"],
      ["No tier set", "31", "7/9"],
    ]);
  });

  it("leaves the tier table out when the API sent no tiers", async () => {
    openBoard({ world: worldOf({ ...launchBoard, by_tier: [] }) });
    await board();

    expect(screen.queryByRole("table", { name: "Progress by tier" })).not.toBeInTheDocument();
  });
});

describe("BoardSummary: who needs to act", () => {
  const rolesTable = () =>
    screen.getByRole("table", { name: "Assets by approver role and status" });

  it("has a row per approver role and a column per status that any role has", async () => {
    openBoard();
    await board();

    // The Webinar has no approver, so "not available" is in no role's row and has no column.
    expect(
      within(rolesTable())
        .getAllByRole("columnheader")
        .map((header) => header.textContent),
    ).toEqual(["Role", "To draft", "Drafting", "Draft failed", "Ready for review"]);
    expect(rowsOf(rolesTable())).toEqual([
      ["Product marketingYou", "1", "1", "1", "1"],
      ["Enablement", "0", "1", "0", "0"],
      ["Operations", "1", "0", "0", "1"],
    ]);
  });

  it("marks only the roles the person holds", async () => {
    openBoard({ me: peytonMe });
    await board();

    expect(
      within(within(rolesTable()).getByRole("rowheader", { name: /^Enablement/ })).getByText("You"),
    ).toBeInTheDocument();
    expect(
      within(
        within(rolesTable()).getByRole("rowheader", { name: /^Product marketing/ }),
      ).queryByText("You"),
    ).not.toBeInTheDocument();
  });

  it("says that a shared asset is counted under each role, and shows rows that add up to more than the launch", async () => {
    openBoard();
    await board();

    expect(
      screen.getByText(
        /An asset two roles can approve counts under each, so the rows can add up to more/,
      ),
    ).toBeInTheDocument();
    // The Datasheet is Product marketing's and Enablement's, and drafting: two rows show 1, the launch says 1.
    const stands = screen.getByRole("region", { name: "Where the launch stands" });
    expect(within(stands).getByText("Drafting: 1")).toBeInTheDocument();
    const drafting = rowsOf(rolesTable()).map((row) => Number(row[2]));
    expect(drafting.reduce((total, count) => total + count, 0)).toBe(2);
  });

  it("shows the API's by_role counts as sent, whatever the board's cells say", async () => {
    const skewed: Board = {
      ...launchBoard,
      by_role: launchBoard.by_role.map((row) => ({
        ...row,
        readiness: readinessOf([
          ...Array.from({ length: 7 }, (_, index) =>
            boardCell(ALPHA_ONE, `asset-${index}`, "ready_for_review"),
          ),
        ]),
      })),
    };
    openBoard({ world: worldOf(skewed) });
    await board();

    expect(
      within(rolesTable())
        .getAllByRole("columnheader")
        .map((header) => header.textContent),
    ).toEqual(["Role", "Ready for review"]);
    expect(rowsOf(rolesTable()).map(([, count]) => count)).toEqual(["7", "7", "7"]);
  });

  it("says so when no asset has an approver", async () => {
    openBoard({ world: worldOf({ ...launchBoard, by_role: [] }) });
    await board();

    expect(screen.getByText("No asset on this board has an approver yet.")).toBeInTheDocument();
    expect(screen.queryByRole("table", { name: "Assets by approver role and status" })).toBeNull();
  });
});

describe("BoardSummary: waiting for your review", () => {
  const reviewBoard = withCells(launchBoard, [
    boardCell(ALPHA_ONE, "brief", "ready_for_review", { can_review: true }),
    boardCell(ALPHA_TWO, "brief", "ready_for_review"),
    boardCell(ALPHA_TWO, "battlecard", "ready_for_review"),
  ]);

  it("turns on the board's review filter and keeps it in the address", async () => {
    const { user, router } = openBoard({ world: worldOf(reviewBoard) });
    const table = await board();
    expect(shownRows(table)).toHaveLength(3);

    await user.click(screen.getByRole("button", { name: "Waiting for your review: 1" }));

    expect(screen.getByRole("button", { name: "Ready for my review: 1" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(shownRows(table)).toEqual([expect.stringContaining("Alpha one")]);
    expect(router.state.location.search).toMatchObject({ mine: true });
  });

  it("is not there when nothing waits for the person", async () => {
    // The API counts per person: for Peyton none of the fixture's cells is theirs to review.
    openBoard({ me: peytonMe });
    await board();

    expect(
      screen.queryByRole("button", { name: /^Waiting for your review/ }),
    ).not.toBeInTheDocument();
  });
});
