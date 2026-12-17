import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Board, BoardColumn, RoleRef } from "@/api/types";
import {
  adminMe,
  boardCell,
  boardRow,
  draftSummary,
  emptyBoard,
  emptyReadiness,
  FORMAT_NAMES,
  launchBoard,
  launchFixture,
  launchSolution,
  peytonMe,
  priyaMe,
  viewerMe,
  withCells,
} from "@/test/fixtures";
import { launchWorld, solutionHandlers, solutionWorld } from "@/test/handlers";
import {
  ALPHA_ONE,
  ALPHA_TWO,
  board,
  openBoard,
  rowOf,
  shownRows,
  statusesOf,
} from "@/test/boardPage";

const PMM: RoleRef = { key: "pmm", label: "Product marketing" };

/**
 * `n` columns that Product marketing approves and `undefinedCount` that nobody approves (asset types that are
 * not defined yet), with a cell for each solution and column: to draft, or not available for an undefined one.
 */
function wideBoard(n: number, undefinedCount = 0): Board {
  const defined: BoardColumn[] = Array.from({ length: n }, (_, index) => ({
    asset_key: `asset-${index}`,
    name: `Asset ${index}`,
    audience: "internal",
    gate: "g1",
    foundation: false,
    approver_roles: [PMM],
    primary_format: "md",
    primary_format_label: FORMAT_NAMES.md!,
  }));
  const undefinedColumns: BoardColumn[] = Array.from({ length: undefinedCount }, (_, index) => ({
    asset_key: `undefined-${index}`,
    name: `Undefined ${index}`,
    audience: null,
    gate: null,
    foundation: false,
    approver_roles: [],
    primary_format: null,
    primary_format_label: null,
  }));
  const columns = [...defined, ...undefinedColumns];
  const rows = launchBoard.rows.slice(0, 2);
  const cells = rows.flatMap((row) =>
    columns.map((column) =>
      boardCell(
        row.solution_id,
        column.asset_key,
        column.approver_roles.length > 0 ? "to_draft" : "not_available",
      ),
    ),
  );
  return withCells({ ...launchBoard, columns, rows, cells, coverage: [] }, cells);
}

const worldOf = (board: Board) => launchWorld({ boards: { [launchFixture.id]: board } });

describe("BoardMatrix: the grid", () => {
  it("groups the columns by the role that approves them, with a cell for every plan item", async () => {
    openBoard();
    const table = await board();

    // The API sent Brief, Datasheet, Battlecard, Webinar. Product marketing approves the first two (the Datasheet
    // shares it with Enablement and sits under the first role), Operations the Battlecard, and nobody the Webinar.
    const [groups, columns] = within(table).getAllByRole("row");
    expect(
      within(groups!)
        .getAllByRole("columnheader")
        .slice(1)
        .map((header) => header.textContent),
    ).toEqual(["Solution", "Product marketingYou", "Operations", "Not defined yet (1)"]);
    expect(
      within(columns!)
        .getAllByRole("columnheader")
        .map((header) => header.textContent),
    ).toEqual(["Brief", "Datasheet", "Battlecard"]);

    // Each cell draws the API's status as an icon; a column outside a solution's plan is a dash.
    expect(statusesOf(rowOf(table, "Alpha one"))).toEqual([
      "ready_for_review",
      "drafting",
      "to_draft",
    ]);
    expect(statusesOf(rowOf(table, "Alpha two"))).toEqual([
      "draft_failed",
      "none",
      "ready_for_review",
    ]);
    // Beta three has no tier: only the Brief is planned.
    expect(statusesOf(rowOf(table, "Beta three"))).toEqual(["to_draft", "none", "none"]);
    expect(
      within(rowOf(table, "Beta three")).getAllByText("Not in this solution's plan"),
    ).toHaveLength(2);
  });

  it("puts the file type, and a mark for the foundation and for an external audience, under each name", async () => {
    openBoard();
    const table = await board();
    const meta = within(table).getAllByRole("row")[2]!;
    const [brief, datasheet, battlecard] = within(meta).getAllByRole("cell");

    // The file type is drawn as ".md" and read as its words; the marks are icons with a hidden word.
    expect(brief).toHaveTextContent(".mdMarkdown (.md)Foundation");
    expect(datasheet).toHaveTextContent(
      ".pdfPDF (.pdf)External audienceAlso approved by Enablement",
    );
    expect(battlecard).toHaveTextContent(".pptxPowerPoint (.pptx)");
    expect(battlecard).not.toHaveTextContent("Foundation");
    expect(battlecard).not.toHaveTextContent("External");
  });

  it("names each solution with its Aha! reference and whether the last import changed it", async () => {
    openBoard();
    const table = await board();

    const alphaOne = within(table).getByRole("rowheader", { name: /Alpha one/ });
    expect(alphaOne).toHaveTextContent("ALPHA-1");
    expect(alphaOne).toHaveTextContent("Changed in the last import");
    expect(within(alphaOne).getByRole("link", { name: "Alpha one" })).toHaveAttribute(
      "href",
      `/solutions/${ALPHA_ONE}`,
    );
    // The tier is in the group heading, not repeated on every row.
    expect(alphaOne).not.toHaveTextContent("Big launch");
    const betaThree = within(table).getByRole("rowheader", { name: /Beta three/ });
    expect(betaThree).not.toHaveTextContent("Changed in the last import");
  });

  it("gives every cell the words in its accessible name: asset, file, status, who and when, who approves", async () => {
    openBoard();
    const table = await board();
    const alphaOne = rowOf(table, "Alpha one");

    const ready = within(alphaOne).getByRole("link", {
      name: /^Brief\. Markdown \(\.md\)\. Ready for review, by Priya Marketing, .+\. Approved by Product marketing\.$/,
    });
    // The card replaces a native tooltip, so the link has no `title` to show a second one over it.
    expect(ready).not.toHaveAttribute("title");
    // A status with no draft has no drafter or time to add; a shared asset names both roles.
    expect(
      within(alphaOne).getByRole("link", {
        name: "Datasheet. PDF (.pdf). Drafting. Approved by Product marketing or Enablement.",
      }),
    ).toBeInTheDocument();
    expect(
      within(alphaOne).getByRole("link", {
        name: "Battlecard. PowerPoint (.pptx). To draft. Approved by Operations.",
      }),
    ).toBeInTheDocument();
  });

  it("opens a draft in the Drafts tab, and a cell with no draft in the plan", async () => {
    openBoard();
    const table = await board();
    const alphaOne = rowOf(table, "Alpha one");

    expect(within(alphaOne).getByRole("link", { name: /^Brief\./ })).toHaveAttribute(
      "href",
      `/solutions/${ALPHA_ONE}?tab=drafts&asset=brief`,
    );
    expect(within(alphaOne).getByRole("link", { name: /^Battlecard\./ })).toHaveAttribute(
      "href",
      `/solutions/${ALPHA_ONE}?tab=plan`,
    );
    expect(
      within(rowOf(table, "Alpha two")).getByRole("link", { name: /^Brief\./ }),
    ).toHaveAttribute("href", `/solutions/${ALPHA_TWO}?tab=plan`);
  });

  it("lands on that asset's draft when a cell is opened", async () => {
    const solution = solutionWorld({
      solution: launchSolution,
      assets: [draftSummary("classify", "Classify"), draftSummary("brief", "Brief")],
    });
    const { user, router } = openBoard({ extra: solutionHandlers(solution) });
    const table = await board();

    await user.click(within(rowOf(table, "Alpha one")).getByRole("link", { name: /^Brief\./ }));

    expect(router.state.location.pathname).toBe(`/solutions/${ALPHA_ONE}`);
    expect(router.state.location.search).toEqual({ tab: "drafts", asset: "brief" });
    expect(await screen.findByRole("tab", { name: "Brief", selected: true })).toBeVisible();
  });

  it("says so when the launch has no solutions", async () => {
    openBoard({ world: worldOf(emptyBoard) });
    expect(await screen.findByText("No solutions on the board yet")).toBeInTheDocument();
  });

  it("says so when solutions have no tier and so nothing is planned", async () => {
    const unplanned = { ...launchBoard, columns: [], cells: [], summary: emptyReadiness };
    openBoard({ world: worldOf(unplanned) });
    expect(await screen.findByText(/No assets are planned yet/)).toBeInTheDocument();
  });

  it("is a table with row and column headers, described once, so a screen reader announces them", async () => {
    openBoard();
    const table = await board();

    expect(shownRows(table)).toHaveLength(3);
    expect(within(table).getAllByRole("rowheader")[0]).toHaveAttribute("scope", "rowgroup");
    expect(
      within(table).getByRole("columnheader", { name: "Battlecard, Approved by Operations" }),
    ).toHaveAttribute("scope", "col");
    expect(within(table).getByRole("columnheader", { name: /^Operations/ })).toHaveAttribute(
      "scope",
      "colgroup",
    );
    expect(table).toHaveAccessibleDescription(/^3 solutions by 3 assets, grouped by the role/);
  });

  it("has a skip link that moves focus past the board", async () => {
    const { user } = openBoard();
    await board();

    await user.click(screen.getByRole("link", { name: "Skip the board" }));

    expect(screen.getByText("End of the launch board")).toHaveFocus();
  });

  it("explains the icons in a key", async () => {
    openBoard();
    await board();

    const key = within(screen.getByRole("list", { name: "Key to the board" }));
    for (const word of [
      "Deferred",
      "Not available",
      "Minor",
      "Moderate",
      "Major",
      "Outlined: you can review it",
      "Not in this solution's plan",
      "Foundation",
      "External audience",
    ]) {
      expect(key.getByText(new RegExp(word))).toBeInTheDocument();
    }
  });

  it("marks the cells the filters match", async () => {
    const { user } = openBoard();
    const table = await board();

    await user.selectOptions(screen.getByRole("combobox", { name: "Status" }), "draft_failed");

    const failed = within(rowOf(table, "Alpha two")).getByRole("link", { name: /^Brief\./ });
    expect(failed.closest("td")).toHaveClass("ring-2");
    expect(
      within(rowOf(table, "Alpha two"))
        .getByRole("link", { name: /^Battlecard\./ })
        .closest("td"),
    ).not.toHaveClass("ring-2");
  });
});

describe("BoardMatrix: tiers", () => {
  const tierButtons = (table: HTMLElement) =>
    within(table)
      .getAllByRole("button", { expanded: true })
      .map((button) => button.textContent);

  it("groups the solutions under a tier heading, in the catalog's order with no tier last", async () => {
    openBoard();
    const table = await board();

    expect(tierButtons(table)).toEqual([
      "Big launch 1 solution",
      "Small launch 1 solution",
      "No tier set 1 solution",
    ]);
    // Each group holds its own solutions.
    expect(shownRows(table)).toEqual([
      expect.stringContaining("Alpha one"),
      expect.stringContaining("Alpha two"),
      expect.stringContaining("Beta three"),
    ]);
  });

  it("folds a tier to its heading and opens it again", async () => {
    const { user } = openBoard();
    const table = await board();

    await user.click(within(table).getByRole("button", { name: /^Small launch/ }));

    expect(within(table).getByRole("button", { name: /^Small launch/ })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    expect(shownRows(table)).toHaveLength(2);
    expect(within(table).queryByRole("rowheader", { name: /Alpha two/ })).not.toBeInTheDocument();

    await user.click(within(table).getByRole("button", { name: /^Small launch/ }));
    expect(shownRows(table)).toHaveLength(3);
  });

  it("leaves out a tier no solution is left in after a filter", async () => {
    const { user } = openBoard();
    const table = await board();

    await user.type(screen.getByRole("textbox", { name: "Search solutions" }), "beta");

    expect(tierButtons(table)).toEqual(["No tier set 1 solution"]);
  });
});

describe("BoardMatrix: selecting solutions", () => {
  it("ticks only the solutions that are drawn, so a folded tier keeps what it had", async () => {
    const { user } = openBoard();
    const table = await board();

    await user.click(within(table).getByRole("button", { name: /^Small launch/ }));
    await user.click(within(table).getByRole("checkbox", { name: "Select all solutions shown" }));

    expect(within(table).getByRole("checkbox", { name: "Select Alpha one" })).toBeChecked();
    expect(within(table).getByRole("checkbox", { name: "Select Beta three" })).toBeChecked();
    expect(screen.getByText(/For the 2 solutions ticked\./)).toBeInTheDocument();

    // Opened again, the folded tier's solution was not ticked behind its heading.
    await user.click(within(table).getByRole("button", { name: /^Small launch/ }));
    expect(within(table).getByRole("checkbox", { name: "Select Alpha two" })).not.toBeChecked();
    expect(
      within(table).getByRole("checkbox", { name: "Select all solutions shown" }),
    ).toHaveProperty("indeterminate", true);
  });
});

describe("BoardMatrix: the columns nobody approves", () => {
  const folded = () => screen.getByRole("button", { name: "Not defined yet (1)" });

  it("folds them into a slot that is closed by default", async () => {
    openBoard();
    const table = await board();

    expect(folded()).toHaveAttribute("aria-expanded", "false");
    expect(within(table).queryByRole("columnheader", { name: "Webinar" })).not.toBeInTheDocument();
    // The checkbox, the solution, three assets and the folded slot.
    expect(table.querySelectorAll("colgroup col")).toHaveLength(6);
  });

  it("opens them on request, and folds them again", async () => {
    const { user } = openBoard();
    const table = await board();

    await user.click(folded());

    expect(folded()).toHaveAttribute("aria-expanded", "true");
    // A column with no approver and no file has nothing to say, so its name and tooltip are as they were.
    const webinar = within(table).getByRole("columnheader", { name: "Webinar" });
    expect(webinar).not.toHaveAttribute("title");
    expect(webinar).not.toHaveAttribute("aria-label");
    expect(statusesOf(rowOf(table, "Alpha one"))).toEqual([
      "ready_for_review",
      "drafting",
      "to_draft",
      "not_available",
    ]);
    expect(table.querySelectorAll("colgroup col")).toHaveLength(6);

    await user.click(folded());
    expect(within(table).queryByRole("columnheader", { name: "Webinar" })).not.toBeInTheDocument();
  });

  it("has no slot when every column has an approver", async () => {
    const approved = {
      ...launchBoard,
      columns: launchBoard.columns.slice(0, 3),
      cells: launchBoard.cells.filter((cell) => cell.asset_key !== "webinar"),
    };
    openBoard({ world: worldOf(approved) });
    await board();

    expect(screen.queryByRole("button", { name: /Not defined yet/ })).not.toBeInTheDocument();
  });
});

describe("BoardMatrix: width", () => {
  const widths = (table: HTMLElement) =>
    Array.from(table.querySelectorAll("colgroup col")).map(
      (col) => (col as HTMLElement).style.width,
    );

  it("keeps a cell 44 px wide up to the 15th column and narrows it to 40 px from the 16th", async () => {
    openBoard({ world: worldOf(wideBoard(15)) });
    const table = await board();
    expect(widths(table).slice(2)).toEqual(Array(15).fill("44px"));
  });

  it("narrows every cell once there are 16", async () => {
    openBoard({ world: worldOf(wideBoard(16)) });
    const table = await board();
    expect(widths(table).slice(2)).toEqual(Array(16).fill("40px"));
    // The table is as wide as its parts: 28 + 240 + 16 x 40.
    expect(table.style.width).toBe(`${28 + 240 + 16 * 40}px`);
  });

  // The widest a launch can be and still fit the 976 px a 1280 px window leaves: 17 defined columns at 40 px
  // and the folded slot of 24 px, 972 px in all.
  it("fits 17 defined columns and the folded slot in 972 px, with every cell 40 px", async () => {
    openBoard({ world: worldOf(wideBoard(17, 1)) });
    const table = await board();

    expect(widths(table)).toEqual([
      "28px",
      "240px",
      ...Array(17).fill("40px"),
      // The folded slot.
      "24px",
    ]);
    expect(table.style.width).toBe(`${28 + 240 + 17 * 40 + 24}px`);
    expect(within(table).queryByRole("columnheader", { name: "Undefined 0" })).toBeNull();
  });

  it("opens the fold: the columns nobody approves count towards the 40 px, and the slot goes", async () => {
    const { user } = openBoard({ world: worldOf(wideBoard(17, 1)) });
    const table = await board();

    await user.click(screen.getByRole("button", { name: "Not defined yet (1)" }));

    expect(widths(table)).toEqual(["28px", "240px", ...Array(18).fill("40px")]);
    expect(table.style.width).toBe(`${28 + 240 + 18 * 40}px`);
    expect(within(table).getByRole("columnheader", { name: "Undefined 0" })).toBeInTheDocument();
  });

  it("narrows the cells only when the columns nobody approves are open, at 15 defined and 1 folded", async () => {
    const { user } = openBoard({ world: worldOf(wideBoard(15, 1)) });
    const table = await board();

    // Closed, 15 columns are shown: 44 px each and the 24 px slot.
    expect(widths(table).slice(2)).toEqual([...Array(15).fill("44px"), "24px"]);
    expect(table.style.width).toBe(`${28 + 240 + 15 * 44 + 24}px`);

    await user.click(screen.getByRole("button", { name: "Not defined yet (1)" }));
    // Open, 16 columns are shown: 40 px each.
    expect(widths(table).slice(2)).toEqual(Array(16).fill("40px"));
    expect(table.style.width).toBe(`${28 + 240 + 16 * 40}px`);

    await user.click(screen.getByRole("button", { name: "Not defined yet (1)" }));
    expect(widths(table).slice(2)).toEqual([...Array(15).fill("44px"), "24px"]);
  });

  it("fits 16 defined columns and the slot in 932 px", async () => {
    openBoard({ world: worldOf(wideBoard(16, 1)) });
    const table = await board();

    expect(table.style.width).toBe(`${28 + 240 + 16 * 40 + 24}px`);
    expect(statusesOf(rowOf(table, "Alpha one"))).toEqual([
      ...Array(16).fill("to_draft"),
      // The folded slot has no cell.
    ]);
  });
});

describe("BoardMatrix: the card on hover and focus", () => {
  const card = () => screen.queryByTestId("board-cell-card");
  const briefOfAlphaOne = async () => {
    const table = await board();
    return within(rowOf(table, "Alpha one")).getByRole("link", { name: /^Brief\./ });
  };

  it("opens on keyboard focus with what the icon stands for, and closes on Escape", async () => {
    const { user } = openBoard();
    const link = await briefOfAlphaOne();

    act(() => link.focus());

    const open = await screen.findByTestId("board-cell-card");
    expect(open).toHaveTextContent("Brief");
    expect(open).toHaveTextContent(".md");
    expect(open).toHaveTextContent("Markdown (.md)");
    expect(open).toHaveTextContent("Approved by Product marketing");
    expect(open).toHaveTextContent("Ready for review");
    expect(open).toHaveTextContent("Drafted by Priya Marketing");
    expect(open).toHaveTextContent("Select to open the draft.");
    // It says what the link's name says, so a screen reader needs nothing from it.
    expect(open).toHaveAttribute("aria-hidden", "true");

    await user.keyboard("{Escape}");
    expect(card()).toBeNull();
    // Focus stays on the cell.
    expect(link).toHaveFocus();
  });

  it("closes when focus leaves the cell", async () => {
    openBoard();
    const link = await briefOfAlphaOne();

    act(() => link.focus());
    await screen.findByTestId("board-cell-card");
    act(() => link.blur());

    expect(card()).toBeNull();
  });

  it("opens on hover, and closes a moment after the pointer leaves", async () => {
    const { user } = openBoard();
    const link = await briefOfAlphaOne();

    await user.hover(link);
    expect(await screen.findByTestId("board-cell-card")).toHaveTextContent("Ready for review");

    await user.unhover(link);
    await waitFor(() => expect(card()).toBeNull());
  });

  it("stays open while the pointer is on the card itself (WCAG 1.4.13: hoverable)", async () => {
    const { user } = openBoard();
    const link = await briefOfAlphaOne();

    await user.hover(link);
    const open = await screen.findByTestId("board-cell-card");
    await user.unhover(link);
    await user.hover(open);
    await new Promise((resolve) => setTimeout(resolve, 300));

    expect(card()).toBe(open);
    await user.unhover(open);
    await waitFor(() => expect(card()).toBeNull());
  });

  it("follows the board while the card is open: a draft that finishes changes what it says", async () => {
    const { queryClient } = openBoard();
    const link = await briefOfAlphaOne();

    act(() => link.focus());
    expect(await screen.findByTestId("board-cell-card")).toHaveTextContent("Ready for review");

    act(() =>
      queryClient.setQueryData(
        ["launches", launchFixture.id, "board"],
        withCells(
          launchBoard,
          launchBoard.cells.map((cell) =>
            cell.solution_id === ALPHA_ONE && cell.asset_key === "brief"
              ? boardCell(ALPHA_ONE, "brief", "approved", {
                  version_id: "version-approved",
                  reviewed_by: { id: peytonMe.id, display_name: peytonMe.display_name },
                  reviewed_at: "2026-12-12T11:00:00Z",
                })
              : cell,
          ),
        ),
      ),
    );

    await waitFor(() => expect(card()).toHaveTextContent("Approved by Peyton Enablement"));
  });

  it("goes when its cell does, for a filter that takes the solution off the board", async () => {
    const { user } = openBoard();
    const link = await briefOfAlphaOne();

    act(() => link.focus());
    await screen.findByTestId("board-cell-card");
    await user.type(screen.getByRole("textbox", { name: "Search solutions" }), "beta");

    expect(card()).toBeNull();
  });

  it("says a stale draft's severity and that a deferred one waits", async () => {
    const stale = withCells(launchBoard, [
      boardCell(ALPHA_ONE, "brief", "needs_update", {
        version_id: "version-1",
        severity: "moderate",
        stale_since: "2026-12-14T09:00:00Z",
      }),
      boardCell(ALPHA_ONE, "datasheet", "needs_update", {
        version_id: "version-2",
        severity: "minor",
        deferred: true,
        stale_since: "2026-12-14T09:00:00Z",
        last_change_by: { id: priyaMe.id, display_name: priyaMe.display_name },
      }),
    ]);
    openBoard({ world: worldOf(stale) });
    const table = await board();
    const alphaOne = rowOf(table, "Alpha one");

    act(() =>
      within(alphaOne)
        .getByRole("link", { name: /^Brief\./ })
        .focus(),
    );
    expect((await screen.findByTestId("board-cell-card")).textContent).toContain(
      "Needs update · Moderate",
    );

    act(() =>
      within(alphaOne)
        .getByRole("link", { name: /^Datasheet\./ })
        .focus(),
    );
    await waitFor(() => expect(card()?.textContent).toContain("Deferred · Minor"));
    expect(card()).toHaveTextContent("Changed by Priya Marketing");
  });

  it("tells the person when a draft is theirs to review", async () => {
    const mine = withCells(launchBoard, [
      boardCell(ALPHA_ONE, "brief", "ready_for_review", { can_review: true }),
    ]);
    openBoard({ world: worldOf(mine) });
    const table = await board();
    const link = within(rowOf(table, "Alpha one")).getByRole("link", { name: /^Brief\./ });

    expect(link).toHaveAccessibleName(/You can review it\.$/);
    act(() => link.focus());
    expect(await screen.findByTestId("board-cell-card")).toHaveTextContent(
      "You can review this draft.",
    );
  });

  it("says a cell with no draft opens the plan", async () => {
    openBoard();
    const table = await board();

    act(() =>
      within(rowOf(table, "Beta three"))
        .getByRole("link", { name: /^Brief\./ })
        .focus(),
    );

    expect(await screen.findByTestId("board-cell-card")).toHaveTextContent(
      "Select to open the plan.",
    );
  });
});

describe("BoardMatrix: who approves what", () => {
  /** The "Who approves what" list: the role's `li` for each role label. */
  async function roleLists() {
    const roles = await screen.findByRole("list", { name: "Approver roles" });
    return {
      roles,
      of: (label: string) => {
        const item = within(roles)
          .getAllByRole("listitem")
          .find((entry) => entry.querySelector("p")?.textContent?.startsWith(label));
        if (!item) throw new Error(`no role ${label}`);
        return item;
      },
    };
  }
  const assetsOf = (item: HTMLElement) =>
    within(item)
      .getAllByRole("listitem")
      .map((entry) => entry.textContent);

  it("is closed by default, because the grid and the summary already group by role", async () => {
    const { user } = openBoard();
    const { roles } = await roleLists();

    const details = roles.closest("details")!;
    expect(details).not.toHaveAttribute("open");
    expect(within(details).getByText("Who approves what")).toBeInTheDocument();

    await user.click(within(details).getByText("Who approves what"));
    expect(details).toHaveAttribute("open");
  });

  it("lists each approver role with the assets it approves, above the grid", async () => {
    openBoard();
    const { roles, of } = await roleLists();

    // An asset two roles may approve is under both, naming the other; the Webinar has no approver.
    expect(assetsOf(of("Product marketing"))).toEqual(["Brief", "Datasheet (also Enablement)"]);
    expect(assetsOf(of("Enablement"))).toEqual(["Datasheet (also Product marketing)"]);
    expect(assetsOf(of("Operations"))).toEqual(["Battlecard"]);
    expect(within(roles).queryByText("Webinar")).not.toBeInTheDocument();
    const table = await board();
    expect(
      roles.closest("details")!.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it.each([
    { who: "Priya (Product marketing)", me: priyaMe, mine: ["Product marketing"] },
    { who: "Peyton (Enablement)", me: peytonMe, mine: ["Enablement"] },
    { who: "an administrator, who holds no approver role", me: adminMe, mine: [] },
    { who: "a viewer", me: viewerMe, mine: [] },
  ])("shows $who the same list and marks only their own roles", async ({ me, mine }) => {
    openBoard({ me });
    const { of } = await roleLists();

    for (const label of ["Product marketing", "Enablement", "Operations"]) {
      const marked = within(of(label)).queryByText("You") !== null;
      expect(marked, label).toBe(mine.includes(label));
    }
    expect(assetsOf(of("Operations"))).toEqual(["Battlecard"]);
  });

  it("marks the signed-in person's roles in the grid's headers too", async () => {
    openBoard({ me: peytonMe });
    const table = await board();

    // Enablement approves no column first (the Datasheet is Product marketing's), so Peyton is marked nowhere here.
    expect(within(table).queryByText("You")).not.toBeInTheDocument();
  });

  it("says in each column's tooltip what file it is and who approves it", async () => {
    openBoard();
    const table = await board();

    const header = (name: string) => within(table).getByRole("columnheader", { name });
    expect(header("Brief, Foundation, Approved by Product marketing")).toHaveAttribute(
      "title",
      "Deliverable: Markdown (.md). Approved by Product marketing.",
    );
    // Either of two roles: "A or B", from the API's labels.
    expect(header("Datasheet, Approved by Product marketing or Enablement")).toHaveAttribute(
      "title",
      "Deliverable: PDF (.pdf). Approved by Product marketing or Enablement.",
    );
    expect(header("Battlecard, Approved by Operations")).toHaveAttribute(
      "title",
      "Deliverable: PowerPoint (.pptx). Approved by Operations.",
    );
  });

  it("shows no list when no asset has an approver", async () => {
    const unapproved = {
      ...launchBoard,
      columns: launchBoard.columns.map((column) => ({ ...column, approver_roles: [] })),
    };
    openBoard({ world: worldOf(unapproved) });
    await board();

    expect(screen.queryByText("Who approves what")).not.toBeInTheDocument();
  });
});

describe("BoardMatrix: a large launch", () => {
  // 8 + 22 + 46 solutions in three tiers, as a launch of 76 would be.
  const TIERS = [
    { key: "tier_big", label: "Big launch", count: 8 },
    { key: "tier_small", label: "Small launch", count: 22 },
    { key: "tier_minor", label: "Minor launch", count: 46 },
  ];
  const rows = TIERS.flatMap((tier) =>
    Array.from({ length: tier.count }, (_, index) =>
      boardRow(`${tier.key}-${index}`, `${tier.label} solution ${index + 1}`, {
        tier_key: tier.key,
        tier_label: tier.label,
      }),
    ),
  );
  const columns = launchBoard.columns.slice(0, 3);
  const cells = rows.flatMap((row, index) =>
    columns.map((column) =>
      boardCell(
        row.solution_id,
        column.asset_key,
        // One in five solutions has a draft that is waiting for a review.
        index % 5 === 0 && column.asset_key === "brief" ? "ready_for_review" : "to_draft",
        index % 5 === 0 && column.asset_key === "brief" ? { can_review: true } : {},
      ),
    ),
  );
  const big = withCells({ ...launchBoard, columns, rows, cells, coverage: [] }, cells);

  it("shows every solution under its tier, with each tier's count", async () => {
    openBoard({ world: worldOf(big) });
    const table = await board();

    expect(shownRows(table)).toHaveLength(76);
    expect(
      within(table)
        .getAllByRole("button", { expanded: true })
        .map((button) => button.textContent),
    ).toEqual(["Big launch 8 solutions", "Small launch 22 solutions", "Minor launch 46 solutions"]);
    // The summary reads the API's per-tier counts.
    const byTier = within(screen.getByRole("table", { name: "Progress by tier" }));
    expect(byTier.getByRole("row", { name: /^Big launch 8/ })).toBeInTheDocument();
    expect(byTier.getByRole("row", { name: /^Small launch 22/ })).toBeInTheDocument();
    expect(byTier.getByRole("row", { name: /^Minor launch 46/ })).toBeInTheDocument();
  });

  it("folds a tier of 46 to its heading", async () => {
    const { user } = openBoard({ world: worldOf(big) });
    const table = await board();

    await user.click(within(table).getByRole("button", { name: /^Minor launch/ }));

    expect(shownRows(table)).toHaveLength(30);
  });

  it("filters the whole launch and ticks every solution shown", async () => {
    const { user } = openBoard({ world: worldOf(big) });
    const table = await board();

    await user.click(screen.getByRole("button", { name: /^Ready for my review: / }));
    // 16 of the 76 solutions have a draft the person can review (every fifth one, from the first).
    expect(shownRows(table)).toHaveLength(16);

    await user.click(within(table).getByRole("checkbox", { name: "Select all solutions shown" }));
    expect(screen.getByText(/For the 16 solutions ticked\./)).toBeInTheDocument();
  });
});
