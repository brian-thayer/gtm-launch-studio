import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import {
  boardCell,
  launchBoard,
  launchFixture,
  launchSolution,
  meWith,
  peytonMe,
  priyaMe,
  withCells,
} from "@/test/fixtures";
import {
  launchWorld,
  solutionHandlers,
  solutionWorld,
  type Call,
  type LaunchWorld,
} from "@/test/handlers";
import {
  ALPHA_ONE,
  ALPHA_TWO,
  BETA_THREE,
  GENERATE_PATH,
  board,
  generateCalls,
  openBoard,
  rowOf,
  shownRows,
  statusesOf,
} from "@/test/boardPage";

/** The status select: one labelled control, with the API's count in each option. */
const statusSelect = () => screen.getByRole("combobox", { name: "Status" });

describe("BoardTab: filters", () => {
  it("has a Status select with the API's count in each option, and no count it didn't send", async () => {
    openBoard();
    await board();

    const select = statusSelect();
    expect(select).toHaveValue("");
    expect(
      within(select)
        .getAllByRole("option")
        .map((option) => option.textContent),
    ).toEqual([
      "All statuses",
      "Not available (2)",
      "To draft (2)",
      "Drafting (1)",
      "Draft failed (1)",
      "Ready for review (2)",
      "Changes requested (0)",
      "Approved (0)",
      "Needs update (0)",
      "Approved, needs update (0)",
    ]);
    // A status with no cell can't be chosen: it would show nothing.
    expect(screen.getByRole("option", { name: "Approved (0)" })).toBeDisabled();
    expect(screen.getByRole("option", { name: "Draft failed (1)" })).toBeEnabled();
  });

  it("keeps only the solutions that have a cell in that status, and keeps the choice in the address", async () => {
    const { user, router } = openBoard();
    const table = await board();

    await user.selectOptions(statusSelect(), "draft_failed");

    expect(statusSelect()).toHaveValue("draft_failed");
    expect(shownRows(table)).toEqual([expect.stringContaining("Alpha two")]);
    expect(router.state.location.search).toMatchObject({ tab: "board", status: "draft_failed" });

    // All statuses shows every solution again and clears the address.
    await user.selectOptions(statusSelect(), "");
    expect(shownRows(table)).toHaveLength(3);
    expect(router.state.location.search.status).toBeUndefined();
  });

  it("searches by solution name or Aha! reference, and says when nothing matches", async () => {
    const { user, router } = openBoard();
    const table = await board();
    const search = screen.getByRole("textbox", { name: "Search solutions" });

    await user.type(search, "beta");
    expect(shownRows(table)).toEqual([expect.stringContaining("Beta three")]);
    expect(router.state.location.search).toMatchObject({ q: "beta" });
    await user.clear(search);
    await user.type(search, "alpha-2");
    expect(within(table).getByRole("rowheader", { name: /Alpha two/ })).toBeInTheDocument();
    await user.clear(search);
    expect(router.state.location.search.q).toBeUndefined();
    await user.type(search, "zzz");
    expect(within(table).getByText("No solutions match these filters")).toBeInTheDocument();
  });

  describe("in the address", () => {
    const at = (query: string) => `/launches/${launchFixture.id}?tab=board&${query}`;

    it("restores a status, a search and the review filter from a link", async () => {
      openBoard({ path: at("status=draft_failed&q=alpha") });
      const table = await board();

      expect(statusSelect()).toHaveValue("draft_failed");
      expect(screen.getByRole("textbox", { name: "Search solutions" })).toHaveValue("alpha");
      expect(shownRows(table)).toEqual([expect.stringContaining("Alpha two")]);
    });

    it("reads a search the router turned into a number, and the review filter as a boolean", async () => {
      // `q=2` is parsed as the number 2 and `mine=true` as a boolean by the router.
      const world = launchWorld({
        boards: {
          [launchFixture.id]: withCells(launchBoard, [
            boardCell(ALPHA_ONE, "brief", "ready_for_review", { can_review: true }),
            boardCell(ALPHA_TWO, "brief", "ready_for_review", { can_review: true }),
          ]),
        },
      });
      openBoard({ world, path: at("q=2&mine=true") });
      const table = await board();

      expect(screen.getByRole("textbox", { name: "Search solutions" })).toHaveValue("2");
      expect(screen.getByRole("button", { name: /^Ready for my review/ })).toHaveAttribute(
        "aria-pressed",
        "true",
      );
      expect(shownRows(table)).toEqual([expect.stringContaining("Alpha two")]);
    });

    it("falls back to no filter for a value it does not know", async () => {
      openBoard({ path: at("status=bogus&severity=huge&mine=maybe") });
      const table = await board();

      expect(statusSelect()).toHaveValue("");
      expect(shownRows(table)).toHaveLength(3);
      expect(screen.getByRole("button", { name: /^Ready for my review/ })).toHaveAttribute(
        "aria-pressed",
        "false",
      );
    });

    it("keeps the filters when a solution is opened and the breadcrumb comes back", async () => {
      const { user, router } = openBoard({
        path: at("status=drafting&q=alpha"),
        extra: solutionHandlers(solutionWorld({ solution: launchSolution })),
      });
      const table = await board();

      await user.click(within(table).getByRole("link", { name: "Alpha one" }));
      expect(router.state.location.pathname).toBe(`/solutions/${ALPHA_ONE}`);

      const crumbs = await screen.findByRole("navigation", { name: "Breadcrumb" });
      await user.click(await within(crumbs).findByRole("link", { name: "R1.2027" }));

      expect(router.state.location.pathname).toBe(`/launches/${launchFixture.id}`);
      expect(router.state.location.search).toMatchObject({
        tab: "board",
        status: "drafting",
        q: "alpha",
      });
      expect(await screen.findByRole("combobox", { name: "Status" })).toHaveValue("drafting");
      expect(screen.getByRole("textbox", { name: "Search solutions" })).toHaveValue("alpha");
      expect(shownRows(await board())).toEqual([expect.stringContaining("Alpha one")]);
    });
  });
});

describe("BoardTab: Draft missing assets", () => {
  it("counts first, then queues only the ticked solutions' missing assets", async () => {
    const { user, calls, world } = openBoard();
    const table = await board();

    // Two of the three solutions: Alpha one's Battlecard and Beta three's Brief are the missing ones.
    await user.click(within(table).getByRole("checkbox", { name: "Select Alpha one" }));
    await user.click(within(table).getByRole("checkbox", { name: "Select Beta three" }));
    await user.click(screen.getByRole("button", { name: "Draft missing assets" }));

    const dialog = await screen.findByRole("dialog", { name: "Draft 2 assets for 2 solutions?" });
    expect(generateCalls(calls)).toHaveLength(1);
    expect(generateCalls(calls)[0]!.body).toEqual({
      scope: "missing",
      solution_ids: [ALPHA_ONE, BETA_THREE],
      asset_keys: null,
      dry_run: true,
      include_deferred: false,
    });
    // The dry run changed nothing.
    expect(world.boards[launchFixture.id]).toBe(launchBoard);

    await user.click(within(dialog).getByRole("button", { name: "Draft 2 assets" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(generateCalls(calls)).toHaveLength(2);
    expect(generateCalls(calls)[1]!.body).toEqual({
      scope: "missing",
      solution_ids: [ALPHA_ONE, BETA_THREE],
      asset_keys: null,
      dry_run: false,
      include_deferred: false,
    });
    expect(await screen.findByText("Queued 2 drafts for 2 solutions.")).toBeInTheDocument();
    // The board is read again and shows the new cells as drafting; Alpha two was never touched.
    await waitFor(() =>
      expect(statusesOf(rowOf(table, "Beta three"))).toEqual(["drafting", "none", "none"]),
    );
    expect(statusesOf(rowOf(table, "Alpha two"))).toEqual([
      "draft_failed",
      "none",
      "ready_for_review",
    ]);
    // Focus returns to the button that opened the dialog.
    expect(screen.getByRole("button", { name: "Draft missing assets" })).toHaveFocus();
  });

  it("limits the request to the assets ticked in the picker", async () => {
    const { user, calls } = openBoard();
    await board();

    await user.click(screen.getByText("Assets to draft: all"));
    await user.click(screen.getByRole("checkbox", { name: "Battlecard" }));
    expect(screen.getByText("Assets to draft: 1 selected")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Draft missing assets" }));

    // Every solution, but only the Battlecard: Alpha one's is the one missing.
    await screen.findByRole("dialog", { name: "Draft 1 asset for 1 solution?" });
    expect(generateCalls(calls)[0]!.body).toMatchObject({
      solution_ids: null,
      asset_keys: ["battlecard"],
      dry_run: true,
    });
  });

  it("asks for nothing when everything is drafted or in flight, and says so", async () => {
    const { user } = openBoard();
    const table = await board();

    await user.click(within(table).getByRole("checkbox", { name: "Select Alpha two" }));
    await user.click(screen.getByRole("button", { name: "Draft missing assets" }));

    expect(
      await screen.findByText(/Nothing to draft\. Every planned asset in this selection/),
    ).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("can't confirm a count over the limit: it asks for fewer solutions or assets", async () => {
    const world = launchWorld({ generateCap: 1 });
    const { user, calls } = openBoard({ world });
    await board();

    await user.click(screen.getByRole("button", { name: "Draft missing assets" }));

    const dialog = await screen.findByRole("dialog", { name: /Draft 2 assets for 2 solutions\?/ });
    expect(within(dialog).getByRole("alert")).toHaveTextContent(
      "2 drafts is more than one request can queue. The limit is 1. Select fewer solutions or assets, then try again.",
    );
    expect(within(dialog).getByRole("button", { name: "Draft 2 assets" })).toBeDisabled();
    expect(generateCalls(calls)).toHaveLength(1);
  });

  it("shows the API's reason, which names the limit, when the real request is refused", async () => {
    const refusal = {
      detail:
        "this would queue 70 drafts, more than the limit of 25 for one request: choose fewer solutions or assets",
      cap: 25,
      total: 70,
    };
    const { user } = openBoard({
      overrides: [
        http.post(`*${GENERATE_PATH}`, async ({ request }) => {
          const body = (await request.json()) as { dry_run: boolean };
          return body.dry_run
            ? HttpResponse.json({
                jobs: [],
                counts_by_solution: { [ALPHA_ONE]: 1 },
                total: 1,
                capped: false,
                cap: 25,
                launch_missing: 1,
                review_first: false,
                skipped: [],
              })
            : HttpResponse.json(refusal, { status: 422 });
        }),
      ],
    });
    await board();

    await user.click(screen.getByRole("button", { name: "Draft missing assets" }));
    const dialog = await screen.findByRole("dialog", { name: /Draft 1 asset/ });
    await user.click(within(dialog).getByRole("button", { name: "Draft 1 asset" }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "Could not queue the drafts. This would queue 70 drafts, more than the limit of 25 for one request: choose fewer solutions or assets.",
    );
    // The dialog stays open so the person can cancel and narrow the selection.
    expect(dialog).toBeVisible();
  });

  describe("the review advice for a big launch", () => {
    // The launch fixture has two assets still to draft in all (Alpha one's and Beta three's).
    const ADVICE =
      "This launch has 2 assets still to draft. Draft this batch of 2, review the drafts, then draft the next batch. The app never drafts the next batch for you.";

    it("advises reviewing this batch first when the API says the launch is over its threshold", async () => {
      const { user, calls } = openBoard({ world: launchWorld({ reviewAbove: 1 }) });
      await board();

      await user.click(screen.getByRole("button", { name: "Draft missing assets" }));

      const dialog = await screen.findByRole("dialog", {
        name: /Draft 2 assets for 2 solutions\?/,
      });
      expect(within(dialog).getByRole("note")).toHaveTextContent(ADVICE);
      // Advice only: the request can still be confirmed, and it is sent.
      const confirm = within(dialog).getByRole("button", { name: "Draft 2 assets" });
      expect(confirm).toBeEnabled();
      await user.click(confirm);
      await waitFor(() => expect(generateCalls(calls)).toHaveLength(2));
    });

    it("says nothing at exactly the threshold", async () => {
      const { user } = openBoard({ world: launchWorld({ reviewAbove: 2 }) });
      await board();

      await user.click(screen.getByRole("button", { name: "Draft missing assets" }));

      const dialog = await screen.findByRole("dialog", { name: /Draft 2 assets/ });
      expect(within(dialog).queryByRole("note")).not.toBeInTheDocument();
    });

    it("names the whole launch, not the selection, when only some assets are drafted", async () => {
      const { user } = openBoard({ world: launchWorld({ reviewAbove: 1 }) });
      await board();

      await user.click(screen.getByText("Assets to draft: all"));
      await user.click(screen.getByRole("checkbox", { name: "Battlecard" }));
      await user.click(screen.getByRole("button", { name: "Draft missing assets" }));

      const dialog = await screen.findByRole("dialog", { name: "Draft 1 asset for 1 solution?" });
      expect(within(dialog).getByRole("note")).toHaveTextContent(
        "This launch has 2 assets still to draft. Draft this batch of 1, review the drafts",
      );
    });

    it("keeps the advice on the page after the batch is queued", async () => {
      const { user } = openBoard({ world: launchWorld({ reviewAbove: 1 }) });
      await board();

      await user.click(screen.getByRole("button", { name: "Draft missing assets" }));
      const dialog = await screen.findByRole("dialog");
      await user.click(within(dialog).getByRole("button", { name: "Draft 2 assets" }));

      expect(await screen.findByText("Queued 2 drafts for 2 solutions.")).toBeInTheDocument();
      expect(
        screen.getByText(
          "When these drafts are ready, review them before you ask for the next batch. The app never drafts the next batch for you.",
        ),
      ).toBeInTheDocument();
    });

    it("gives no advice after a batch of a launch under the threshold", async () => {
      const { user } = openBoard();
      await board();

      await user.click(screen.getByRole("button", { name: "Draft missing assets" }));
      const dialog = await screen.findByRole("dialog");
      expect(within(dialog).queryByRole("note")).not.toBeInTheDocument();
      await user.click(within(dialog).getByRole("button", { name: "Draft 2 assets" }));

      expect(await screen.findByText("Queued 2 drafts for 2 solutions.")).toBeInTheDocument();
      expect(
        screen.queryByText(/review them before you ask for the next batch/),
      ).not.toBeInTheDocument();
    });

    it("shows the limit, with a line on batching, for a count the request can't queue", async () => {
      const { user } = openBoard({ world: launchWorld({ generateCap: 1, reviewAbove: 1 }) });
      await board();

      await user.click(screen.getByRole("button", { name: "Draft missing assets" }));

      const dialog = await screen.findByRole("dialog");
      const alert = within(dialog).getByRole("alert");
      expect(alert).toHaveTextContent("The limit is 1.");
      expect(alert).toHaveTextContent(
        "This launch has 2 assets still to draft: draft it in batches, and review each batch before you ask for the next.",
      );
      // The note's "draft this batch" wording would be wrong for a count that can't be queued.
      expect(within(dialog).queryByRole("note")).not.toBeInTheDocument();
    });

    it("names no batching in the limit notice for a launch under the threshold", async () => {
      const { user } = openBoard({ world: launchWorld({ generateCap: 1 }) });
      await board();

      await user.click(screen.getByRole("button", { name: "Draft missing assets" }));

      const dialog = await screen.findByRole("dialog");
      expect(within(dialog).getByRole("alert")).not.toHaveTextContent(/in batches/);
    });
  });

  it("lists the solutions the API skipped, with its reason", async () => {
    const { user } = openBoard({
      overrides: [
        http.post(`*${GENERATE_PATH}`, () =>
          HttpResponse.json({
            jobs: [],
            counts_by_solution: { [ALPHA_ONE]: 1 },
            total: 1,
            capped: false,
            cap: 25,
            launch_missing: 1,
            review_first: false,
            skipped: [{ solution_id: BETA_THREE, reason: "no context yet: add a note first" }],
          }),
        ),
      ],
    });
    await board();

    await user.click(screen.getByRole("button", { name: "Draft missing assets" }));

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Skipped")).toBeInTheDocument();
    expect(
      within(dialog).getByText("Beta three: no context yet: add a note first"),
    ).toBeInTheDocument();
  });

  it("is disabled, with a note, for someone who can read the board but not generate", async () => {
    openBoard({ me: meWith("solution:read") });
    await board();

    const button = screen.getByRole("button", { name: "Draft missing assets" });
    expect(button).toBeDisabled();
    expect(button).toHaveAccessibleDescription(/You can read this board but not generate drafts/);
  });

  it("says how many ticked solutions a filter hides, because they are still drafted", async () => {
    const { user } = openBoard();
    const table = await board();

    await user.click(within(table).getByRole("checkbox", { name: "Select Alpha one" }));
    await user.type(screen.getByRole("textbox", { name: "Search solutions" }), "beta");

    expect(shownRows(table)).toEqual([expect.stringContaining("Beta three")]);
    expect(
      screen.getByText(/For the 1 solution ticked \(1 hidden by the filters\)\./),
    ).toBeInTheDocument();
  });

  it("ticks every solution shown from the header checkbox", async () => {
    const { user } = openBoard();
    const table = await board();

    await user.click(within(table).getByRole("checkbox", { name: "Select Alpha one" }));
    const all = within(table).getByRole("checkbox", { name: "Select all solutions shown" });
    expect(all).toHaveProperty("indeterminate", true);
    await user.click(all);

    for (const name of ["Alpha one", "Alpha two", "Beta three"]) {
      expect(within(table).getByRole("checkbox", { name: `Select ${name}` })).toBeChecked();
    }
    expect(screen.getByText(/For the 3 solutions ticked/)).toBeInTheDocument();
  });
});

// The review states (S36 sent them, S38b shows them): the API's `can_review` says which drafts are the signed-in
// person's to decide, and `summary.ready_for_my_review` counts them.
describe("BoardTab: review", () => {
  const peytonRef = { id: peytonMe.id, display_name: peytonMe.display_name };
  /** Alpha one: a draft for the person to review and an approval. Alpha two: one sent back, one for someone else. */
  const reviewBoard = withCells(launchBoard, [
    boardCell(ALPHA_ONE, "brief", "ready_for_review", { can_review: true }),
    boardCell(ALPHA_ONE, "battlecard", "approved", {
      version: 1,
      version_id: "version-approved",
      reviewed_by: peytonRef,
      reviewed_at: "2026-12-12T11:00:00Z",
      can_review: true,
    }),
    boardCell(ALPHA_TWO, "brief", "changes_requested", {
      version: 1,
      version_id: "version-sent-back",
      reviewed_by: peytonRef,
      reviewed_at: "2026-12-12T11:00:00Z",
    }),
    boardCell(ALPHA_TWO, "battlecard", "ready_for_review"),
    boardCell(BETA_THREE, "brief", "to_draft"),
  ]);
  const withReviews = () => launchWorld({ boards: { [launchFixture.id]: reviewBoard } });

  it("lists the drafts to review with the API's count, and keeps only the solutions that have one", async () => {
    const { user, router } = openBoard({ world: withReviews() });
    const table = await board();

    // One draft is ready and the person can decide on it. Alpha two's ready draft is someone else's.
    const mine = screen.getByRole("button", { name: "Ready for my review: 1" });
    expect(mine).toHaveAttribute("aria-pressed", "false");
    expect(shownRows(table)).toHaveLength(3);

    await user.click(mine);

    expect(mine).toHaveAttribute("aria-pressed", "true");
    expect(shownRows(table)).toEqual([expect.stringContaining("Alpha one")]);
    // It is in the address, so a link or a reload keeps it.
    expect(router.state.location.search).toMatchObject({ mine: true });
    await user.click(mine);
    expect(shownRows(table)).toHaveLength(3);
    expect(router.state.location.search.mine).toBeUndefined();
  });

  it("combines with the status filter", async () => {
    const { user } = openBoard({ world: withReviews() });
    const table = await board();

    await user.click(screen.getByRole("button", { name: "Ready for my review: 1" }));
    await user.selectOptions(statusSelect(), "changes_requested");

    // Alpha one has a draft to review but nothing sent back, and Alpha two the reverse: no solution has both.
    expect(shownRows(table)).toHaveLength(0);
    expect(within(table).getByText("No solutions match these filters")).toBeInTheDocument();
  });

  it("is off when nothing is waiting for the person", async () => {
    openBoard({ me: peytonMe });
    await board();

    // The fixture board has two ready drafts, and `can_review` is false on both.
    expect(screen.getByRole("button", { name: "Ready for my review: 0" })).toBeDisabled();
  });

  it("offers the changes requested and the approved drafts in the status select, with the API's counts", async () => {
    const { user } = openBoard({ world: withReviews() });
    const table = await board();

    expect(screen.getByRole("option", { name: "Approved (1)" })).toBeEnabled();
    await user.selectOptions(statusSelect(), "changes_requested");

    expect(shownRows(table)).toEqual([expect.stringContaining("Alpha two")]);
  });

  it("names who approved or asked for changes in the cell's accessible name, and opens that draft", async () => {
    openBoard({ world: withReviews() });
    const table = await board();

    const approved = within(rowOf(table, "Alpha one")).getByRole("link", { name: /^Battlecard\./ });
    expect(approved).toHaveAccessibleName(
      /^Battlecard\. PowerPoint \(\.pptx\)\. Approved, by Peyton Enablement, .+\. Approved by Operations\. You can review it\.$/,
    );
    expect(approved).toHaveAttribute("href", `/solutions/${ALPHA_ONE}?tab=drafts&asset=battlecard`);
    const sentBack = within(rowOf(table, "Alpha two")).getByRole("link", { name: /^Brief\./ });
    expect(sentBack).toHaveAccessibleName(
      /^Brief\. Markdown \(\.md\)\. Changes requested, by Peyton Enablement, /,
    );
    // A draft nobody has decided on still names who wrote it.
    expect(
      within(rowOf(table, "Alpha one")).getByRole("link", {
        name: /^Brief\. .*Ready for review, by Priya/,
      }),
    ).toBeInTheDocument();
  });

  it("outlines the cells the person can review, and nobody else's", async () => {
    openBoard({ world: withReviews() });
    const table = await board();

    const chipOf = (row: string, asset: RegExp) =>
      within(rowOf(table, row)).getByRole("link", { name: asset }).querySelector("[data-status]");
    expect(chipOf("Alpha one", /^Brief\./)).toHaveClass("outline-2");
    expect(chipOf("Alpha two", /^Battlecard\./)).not.toHaveClass("outline-2");
  });
});

describe("BoardTab: stale drafts", () => {
  const staleBoard = withCells(launchBoard, [
    boardCell(ALPHA_ONE, "brief", "needs_update", {
      version: 1,
      version_id: "version-stale",
      severity: "moderate",
      stale_since: "2026-12-14T09:00:00Z",
    }),
    boardCell(ALPHA_ONE, "battlecard", "approved_needs_update", {
      version: 1,
      version_id: "version-approved-stale",
      severity: "major",
      stale_since: "2026-12-14T09:00:00Z",
    }),
    boardCell(ALPHA_TWO, "brief", "ready_for_review"),
    boardCell(BETA_THREE, "brief", "to_draft"),
  ]);
  const withStale = () => launchWorld({ boards: { [launchFixture.id]: staleBoard } });

  it("shows the API's label for each stale cell, and the count of each in the status select", async () => {
    openBoard({ world: withStale() });
    const table = await board();

    const alphaOne = rowOf(table, "Alpha one");
    const stale = within(alphaOne).getByRole("link", { name: /^Brief\. .*Needs update, moderate/ });
    expect(stale).toHaveAttribute("href", `/solutions/${ALPHA_ONE}?tab=drafts&asset=brief`);
    expect(
      within(alphaOne).getByRole("link", { name: /^Battlecard\. .*Approved, needs update, major/ }),
    ).toBeVisible();
    expect(statusesOf(alphaOne)).toEqual(["needs_update", "none", "approved_needs_update"]);
    expect(screen.getByRole("option", { name: "Needs update (1)" })).toBeEnabled();
    expect(screen.getByRole("option", { name: "Approved, needs update (1)" })).toBeEnabled();
  });

  it("keeps only the solutions with a stale draft when that status is chosen", async () => {
    const { user } = openBoard({ world: withStale() });
    const table = await board();

    await user.selectOptions(statusSelect(), "needs_update");

    expect(shownRows(table)).toEqual([expect.stringContaining("Alpha one")]);
  });

  it("does not count an approved draft that needs an update as done", async () => {
    openBoard({ world: withStale() });
    await board();

    // The API's `done` counts approved drafts only: the stale approval is not in it.
    expect(staleBoard.summary.done).toBe(0);
    expect(screen.getByRole("option", { name: "Approved (0)" })).toBeDisabled();
  });
});

// ---- S38c: severity, deferral and "Update drafts" -----------------------------------------------------------------

describe("BoardTab: freshness", () => {
  // Alpha one: a moderate stale brief, a major stale approval and a minor stale battlecard. Alpha two: a minor
  // stale brief that a person deferred, and a draft that is current. Beta three: nothing drafted.
  const freshBoard = withCells(launchBoard, [
    boardCell(ALPHA_ONE, "brief", "needs_update", {
      version: 1,
      version_id: "version-1",
      severity: "moderate",
      stale_since: "2026-12-14T09:00:00Z",
    }),
    boardCell(ALPHA_ONE, "datasheet", "approved_needs_update", {
      version: 1,
      version_id: "version-2",
      severity: "major",
      stale_since: "2026-12-14T09:00:00Z",
    }),
    boardCell(ALPHA_ONE, "battlecard", "needs_update", {
      version: 1,
      version_id: "version-3",
      severity: "minor",
    }),
    boardCell(ALPHA_TWO, "brief", "needs_update", {
      version: 1,
      version_id: "version-4",
      severity: "minor",
      deferred: true,
      stale_since: "2026-12-14T09:00:00Z",
      last_change_by: { id: priyaMe.id, display_name: priyaMe.display_name },
    }),
    boardCell(ALPHA_TWO, "battlecard", "ready_for_review"),
    boardCell(BETA_THREE, "brief", "to_draft"),
  ]);
  const freshWorld = (overrides: Partial<LaunchWorld> = {}) =>
    launchWorld({ boards: { [launchFixture.id]: freshBoard }, ...overrides });

  it("shows a stale cell's severity as dots and in its name, and a deferred one as a pause", async () => {
    openBoard({ world: freshWorld() });
    const table = await board();

    // Minor, moderate and major wear one, two and three dots beside the icon (decoration: the words say it too).
    const dotsOf = (link: HTMLElement) => link.querySelectorAll("i").length;
    const alphaOne = rowOf(table, "Alpha one");
    const moderate = within(alphaOne).getByRole("link", {
      name: /^Brief\. .*Needs update, moderate/,
    });
    const major = within(alphaOne).getByRole("link", {
      name: /^Datasheet\. .*Approved, needs update, major/,
    });
    const minor = within(alphaOne).getByRole("link", {
      name: /^Battlecard\. .*Needs update, minor/,
    });
    expect([dotsOf(minor), dotsOf(moderate), dotsOf(major)]).toEqual([1, 2, 3]);

    // Deferred keeps the severity: the update is waiting, not gone. The full account is in its name.
    const deferred = within(rowOf(table, "Alpha two")).getByRole("link", { name: /^Brief\./ });
    expect(deferred).toHaveAccessibleName(
      /^Brief\. Markdown \(\.md\)\. Needs update, minor, deferred, changed by Priya Marketing, /,
    );
    expect(dotsOf(deferred)).toBe(1);
    // A pause on the muted tint, so work to do and work that waits never look alike.
    expect(deferred.querySelector("[data-status]")).toHaveClass("bg-muted");
    expect(moderate.querySelector("[data-status]")).not.toHaveClass("bg-muted");
  });

  it("leaves a deferred draft out of a stale status, says so, and shows it under Deferred", async () => {
    const { user } = openBoard({ world: freshWorld() });
    const table = await board();
    // The API's count is for every draft with that status, a deferred one included.
    expect(screen.getByRole("option", { name: "Needs update (3)" })).toBeEnabled();

    await user.selectOptions(statusSelect(), "needs_update");
    expect(shownRows(table)).toEqual([expect.stringContaining("Alpha one")]);
    expect(
      screen.getByText(
        "Drafts you deferred are not shown in this view. Select Deferred to see them.",
      ),
    ).toBeInTheDocument();

    await user.selectOptions(statusSelect(), "deferred");
    expect(statusSelect()).toHaveValue("deferred");
    expect(shownRows(table)).toEqual([expect.stringContaining("Alpha two")]);
    expect(screen.queryByText(/Drafts you deferred are not shown/)).toBeNull();
  });

  it("has no Deferred option while no draft is deferred", async () => {
    const stale = withCells(launchBoard, [
      boardCell(ALPHA_ONE, "brief", "needs_update", { severity: "minor" }),
    ]);
    openBoard({ world: launchWorld({ boards: { [launchFixture.id]: stale } }) });
    await board();

    expect(screen.getByRole("option", { name: "Needs update (1)" })).toBeEnabled();
    expect(screen.queryByRole("option", { name: "Deferred" })).toBeNull();
  });

  it("filters by severity: the work to do, so a deferred draft is left out", async () => {
    const { user } = openBoard({ world: freshWorld() });
    const table = await board();
    const group = screen.getByRole("group", { name: "Filter by severity" });

    await user.click(within(group).getByRole("button", { name: "Major" }));
    expect(within(group).getByRole("button", { name: "Major" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(shownRows(table)).toEqual([expect.stringContaining("Alpha one")]);

    // Alpha two's minor draft is deferred, so Minor alone doesn't bring its solution in...
    await user.click(within(group).getByRole("button", { name: "Minor" }));
    expect(shownRows(table)).toEqual([expect.stringContaining("Alpha one")]);
    expect(screen.getByText(/Drafts you deferred are not shown in this view/)).toBeInTheDocument();
    // ...but Deferred and Minor together do.
    await user.selectOptions(statusSelect(), "deferred");
    expect(shownRows(table)).toEqual([expect.stringContaining("Alpha two")]);

    await user.click(within(group).getByRole("button", { name: "Any severity" }));
    await user.selectOptions(statusSelect(), "");
    expect(shownRows(table)).toHaveLength(3);
  });

  it("offers a severity filter and Update drafts only once a draft is stale", async () => {
    openBoard();
    await board();

    expect(screen.queryByRole("group", { name: "Filter by severity" })).toBeNull();
    expect(screen.queryByRole("group", { name: "Update drafts" })).toBeNull();
  });
});

describe("BoardTab: Update drafts", () => {
  const staleBoard = withCells(launchBoard, [
    boardCell(ALPHA_ONE, "brief", "needs_update", { severity: "moderate" }),
    boardCell(ALPHA_ONE, "datasheet", "approved_needs_update", { severity: "major" }),
    boardCell(ALPHA_ONE, "battlecard", "needs_update", { severity: "minor" }),
    boardCell(ALPHA_TWO, "brief", "needs_update", { severity: "minor", deferred: true }),
    boardCell(ALPHA_TWO, "battlecard", "ready_for_review"),
    boardCell(BETA_THREE, "brief", "to_draft"),
  ]);
  const staleWorld = (overrides: Partial<LaunchWorld> = {}) =>
    launchWorld({ boards: { [launchFixture.id]: staleBoard }, ...overrides });
  const asked = (calls: Call[]) => generateCalls(calls).map((call) => call.body);

  it("starts on the drafts that moved most and leaves out the deferred ones", async () => {
    openBoard({ world: staleWorld() });
    await board();

    const group = screen.getByRole("group", { name: "Update drafts" });
    expect(within(group).getByLabelText("Severity to update")).toHaveValue("moderate");
    expect(
      within(group).getByRole("option", { name: "Moderate and major", selected: true }),
    ).toBeInTheDocument();
    expect(
      within(group).getByRole("checkbox", { name: "Include deferred drafts" }),
    ).not.toBeChecked();
  });

  it("counts first, then queues only what the dry run counted, and only after confirming", async () => {
    const { user, calls, world } = openBoard({ world: staleWorld() });
    const table = await board();

    await user.click(screen.getByRole("button", { name: "Update drafts" }));

    // Moderate and major, not deferred: Alpha one's Brief and Datasheet.
    const dialog = await screen.findByRole("dialog", { name: "Update 2 drafts for 1 solution?" });
    expect(asked(calls)).toEqual([
      {
        scope: "needs_update",
        min_severity: "moderate",
        include_deferred: false,
        solution_ids: null,
        asset_keys: null,
        dry_run: true,
      },
    ]);
    // The dry run changed nothing.
    expect(world.boards[launchFixture.id]).toBe(staleBoard);
    expect(dialog).toHaveTextContent("so an approved draft needs approving again");

    await user.click(within(dialog).getByRole("button", { name: "Update 2 drafts" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(asked(calls)).toHaveLength(2);
    expect(asked(calls)[1]).toMatchObject({ dry_run: false, min_severity: "moderate" });
    expect(await screen.findByText("Queued 2 draft updates for 1 solution.")).toBeInTheDocument();
    // The board is read again: those two are being written, the minor one and the deferred one were left alone.
    const alphaOne = rowOf(table, "Alpha one");
    await waitFor(() =>
      expect(statusesOf(alphaOne)).toEqual(["drafting", "drafting", "needs_update"]),
    );
    expect(
      within(alphaOne).getByRole("link", { name: /^Battlecard\. .*Needs update, minor/ }),
    ).toBeVisible();
    expect(
      within(rowOf(table, "Alpha two")).getByRole("link", { name: /^Brief\. .*, minor, deferred/ }),
    ).toBeVisible();
    // Focus returns to the button that opened the dialog.
    expect(screen.getByRole("button", { name: "Update drafts" })).toHaveFocus();
  });

  it("counts every stale draft, deferred ones too, when asked", async () => {
    const { user, calls } = openBoard({ world: staleWorld() });
    await board();

    await user.selectOptions(screen.getByLabelText("Severity to update"), "minor");
    await user.click(screen.getByRole("checkbox", { name: "Include deferred drafts" }));
    await user.click(screen.getByRole("button", { name: "Update drafts" }));

    await screen.findByRole("dialog", { name: "Update 4 drafts for 2 solutions?" });
    expect(asked(calls)[0]).toMatchObject({ min_severity: "minor", include_deferred: true });
  });

  it("sends only the ticked solutions and assets", async () => {
    const { user, calls } = openBoard({ world: staleWorld() });
    const table = await board();

    await user.selectOptions(screen.getByLabelText("Severity to update"), "minor");
    await user.click(screen.getByRole("checkbox", { name: "Include deferred drafts" }));
    await user.click(within(table).getByRole("checkbox", { name: "Select Alpha two" }));
    await user.click(screen.getByRole("button", { name: "Update drafts" }));

    await screen.findByRole("dialog", { name: "Update 1 draft for 1 solution?" });
    expect(asked(calls)[0]).toMatchObject({ solution_ids: [ALPHA_TWO], asset_keys: null });
  });

  it("says so, and opens no dialog, when nothing needs an update at that severity", async () => {
    const { user } = openBoard({ world: staleWorld() });
    const table = await board();

    await user.selectOptions(screen.getByLabelText("Severity to update"), "major");
    await user.click(within(table).getByRole("checkbox", { name: "Select Alpha two" }));
    await user.click(screen.getByRole("button", { name: "Update drafts" }));

    expect(
      await screen.findByText(
        "Nothing to update. No draft in this selection needs an update at the severity you chose.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("can't confirm a count over the limit", async () => {
    const { user, calls } = openBoard({ world: staleWorld({ generateCap: 1 }) });
    await board();

    await user.click(screen.getByRole("button", { name: "Update drafts" }));

    const dialog = await screen.findByRole("dialog", { name: "Update 2 drafts for 1 solution?" });
    expect(within(dialog).getByRole("alert")).toHaveTextContent(
      "2 drafts is more than one request can queue. The limit is 1. Select fewer solutions or assets, then try again.",
    );
    expect(within(dialog).getByRole("button", { name: "Update 2 drafts" })).toBeDisabled();
    expect(asked(calls)).toHaveLength(1);
  });

  it("is off, with a note, for someone who can read the board but not generate", async () => {
    openBoard({ me: meWith("solution:read"), world: staleWorld() });
    await board();

    const button = screen.getByRole("button", { name: "Update drafts" });
    expect(button).toBeDisabled();
    expect(button).toHaveAccessibleDescription(/You can read this board but not generate drafts/);
  });
});
