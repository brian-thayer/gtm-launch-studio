import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse, type HttpHandler } from "msw";
import { describe, expect, it } from "vitest";
import type { Me } from "@/api/types";
import {
  adminMe,
  boardCell,
  draftSummary,
  emptyBoard,
  emptyReadiness,
  launchBoard,
  launchFixture,
  launchSolution,
  meWith,
  peytonMe,
  priyaMe,
  viewerMe,
  withCells,
} from "@/test/fixtures";
import {
  catalogHandlers,
  launchHandlers,
  launchWorld,
  sessionHandlers,
  solutionHandlers,
  solutionWorld,
  type Call,
  type LaunchWorld,
} from "@/test/handlers";
import { renderApp } from "@/test/renderApp";
import { server } from "@/test/server";

const BOARD_PATH = `/launches/${launchFixture.id}?tab=board`;
const GENERATE_PATH = `/api/launches/${launchFixture.id}/generate`;
const [ALPHA_ONE, ALPHA_TWO, BETA_THREE] = launchBoard.rows.map((row) => row.solution_id) as [
  string,
  string,
  string,
];

/** The board tab as `me`. `overrides` go first: MSW answers with the first handler that matches. */
function openBoard({
  me = priyaMe,
  world = launchWorld(),
  overrides = [],
  extra = [],
}: { me?: Me; world?: LaunchWorld; overrides?: HttpHandler[]; extra?: HttpHandler[] } = {}) {
  const calls: Call[] = [];
  server.use(
    ...overrides,
    ...sessionHandlers({ me }),
    ...catalogHandlers(),
    ...launchHandlers(world, calls),
    ...extra,
  );
  return { ...renderApp(BOARD_PATH), calls, world };
}

const generateCalls = (calls: Call[]) => calls.filter((call) => call.path === GENERATE_PATH);
const board = () => screen.findByRole("table", { name: "Launch board" });
const rowOf = (table: HTMLElement, name: string) =>
  within(table).getByRole("row", { name: new RegExp(name) });

describe("BoardTab: the grid", () => {
  it("renders the API's columns grouped by audience and a cell for every plan item", async () => {
    openBoard();
    const table = await board();

    // The API sent Brief, Datasheet, Battlecard, Webinar. The columns are grouped by audience, in the order
    // each audience first appears, and keep the API's order inside a group.
    const [groups, columns] = within(table).getAllByRole("row");
    expect(
      within(groups!).getByRole("checkbox", { name: "Select all solutions shown" }),
    ).toBeInTheDocument();
    expect(
      within(groups!)
        .getAllByRole("columnheader")
        .slice(1)
        .map((header) => header.textContent),
    ).toEqual(["Solution", "Internal", "External", "Not defined yet"]);
    expect(
      within(columns!)
        .getAllByRole("columnheader")
        .map((h) => h.textContent),
    ).toEqual(["BriefFoundation", "Battlecard", "Datasheet", "Webinar"]);

    // Each cell shows the API's label. A column outside a solution's plan says "(None)".
    const alphaOne = rowOf(table, "Alpha one");
    expect(
      within(alphaOne)
        .getAllByRole("cell")
        .slice(1)
        .map((c) => c.textContent),
    ).toEqual(["Ready for review", "To draft", "Drafting", "Not available"]);
    const alphaTwo = rowOf(table, "Alpha two");
    expect(
      within(alphaTwo)
        .getAllByRole("cell")
        .slice(1)
        .map((c) => c.textContent),
    ).toEqual(["Draft failed", "Ready for review", "(None)", "Not available"]);
    // Beta three has no tier: only the Brief is planned.
    expect(
      within(rowOf(table, "Beta three"))
        .getAllByRole("cell")
        .slice(1)
        .map((c) => c.textContent),
    ).toEqual(["To draft", "(None)", "(None)", "(None)"]);
  });

  it("names each solution with its tier, Aha! reference and whether the last import changed it", async () => {
    openBoard();
    const table = await board();

    const alphaOne = within(table).getByRole("rowheader", { name: /Alpha one/ });
    expect(alphaOne).toHaveTextContent("Big launch");
    expect(alphaOne).toHaveTextContent("ALPHA-1");
    expect(alphaOne).toHaveTextContent("Changed in the last import");
    expect(within(alphaOne).getByRole("link", { name: "Alpha one" })).toHaveAttribute(
      "href",
      `/solutions/${ALPHA_ONE}`,
    );
    const betaThree = within(table).getByRole("rowheader", { name: /Beta three/ });
    expect(betaThree).toHaveTextContent("No tier set");
    expect(betaThree).not.toHaveTextContent("Changed in the last import");
  });

  it("gives every status as text with the drafter and time in the tooltip and accessible name", async () => {
    openBoard();
    const table = await board();
    const alphaOne = rowOf(table, "Alpha one");

    const ready = within(alphaOne).getByRole("link", { name: /^Ready for review, by Priya/ });
    expect(ready).toHaveAttribute("title", expect.stringMatching(/^Ready for review, by Priya/));
    expect(ready).toHaveTextContent("Ready for review");
    // A status with no draft has no drafter or time to add.
    expect(within(alphaOne).getByRole("link", { name: "Drafting" })).toBeInTheDocument();
  });

  it("opens a draft in the Drafts tab, and a cell with no draft in the plan", async () => {
    openBoard();
    const table = await board();
    const alphaOne = rowOf(table, "Alpha one");

    expect(within(alphaOne).getByRole("link", { name: /^Ready for review/ })).toHaveAttribute(
      "href",
      `/solutions/${ALPHA_ONE}?tab=drafts&asset=brief`,
    );
    expect(within(alphaOne).getByRole("link", { name: "To draft" })).toHaveAttribute(
      "href",
      `/solutions/${ALPHA_ONE}?tab=plan`,
    );
    expect(
      within(rowOf(table, "Alpha two")).getByRole("link", { name: "Draft failed" }),
    ).toHaveAttribute("href", `/solutions/${ALPHA_TWO}?tab=plan`);
  });

  it("lands on that asset's draft when a cell is opened", async () => {
    const solution = solutionWorld({
      solution: launchSolution,
      assets: [draftSummary("classify", "Classify"), draftSummary("brief", "Brief")],
    });
    const { user, router } = openBoard({ extra: solutionHandlers(solution) });
    const table = await board();

    await user.click(
      within(rowOf(table, "Alpha one")).getByRole("link", { name: /^Ready for review/ }),
    );

    expect(router.state.location.pathname).toBe(`/solutions/${ALPHA_ONE}`);
    expect(router.state.location.search).toEqual({ tab: "drafts", asset: "brief" });
    expect(await screen.findByRole("tab", { name: "Brief", selected: true })).toBeVisible();
  });

  it("says so when the launch has no solutions", async () => {
    openBoard({ world: launchWorld({ boards: { [launchFixture.id]: emptyBoard } }) });
    expect(await screen.findByText("No solutions on the board yet")).toBeInTheDocument();
  });

  it("says so when solutions have no tier and so nothing is planned", async () => {
    const unplanned = { ...launchBoard, columns: [], cells: [], summary: emptyReadiness };
    openBoard({ world: launchWorld({ boards: { [launchFixture.id]: unplanned } }) });
    expect(await screen.findByText(/No assets are planned yet/)).toBeInTheDocument();
  });

  it("is a table with row and column headers, so a screen reader announces both", async () => {
    openBoard();
    const table = await board();
    expect(within(table).getAllByRole("rowheader")).toHaveLength(3);
    expect(
      within(table).getByRole("columnheader", { name: "Battlecard, Approved by Operations" }),
    ).toHaveAttribute("scope", "col");
    expect(within(table).getByRole("columnheader", { name: "Internal" })).toHaveAttribute(
      "scope",
      "colgroup",
    );
    expect(within(table).getAllByRole("rowheader")[0]).toHaveAttribute("scope", "row");
  });
});

describe("BoardTab: who approves what", () => {
  /** The "Who approves what" list: the role's `li` for each role label. */
  async function roleLists() {
    const roles = await screen.findByRole("list", { name: "Approver roles" });
    const labels = ["Product marketing", "Enablement", "Operations"];
    return {
      roles,
      of: (label: string) => {
        const item = within(roles)
          .getAllByRole("listitem")
          .find((entry) => entry.querySelector("p")?.textContent?.startsWith(label));
        if (!item) throw new Error(`no role ${label} among ${labels.join(", ")}`);
        return item;
      },
    };
  }
  const assetsOf = (item: HTMLElement) =>
    within(item)
      .getAllByRole("listitem")
      .map((entry) => entry.textContent);

  it("lists each approver role with the assets it approves, above the grid, open", async () => {
    openBoard();
    const { roles, of } = await roleLists();

    const details = roles.closest("details");
    expect(details).toHaveAttribute("open");
    expect(within(details!).getByText("Who approves what")).toBeInTheDocument();
    // An asset two roles may approve is under both, naming the other; the Webinar has no approver.
    expect(assetsOf(of("Product marketing"))).toEqual(["Brief", "Datasheet (also Enablement)"]);
    expect(assetsOf(of("Enablement"))).toEqual(["Datasheet (also Product marketing)"]);
    expect(assetsOf(of("Operations"))).toEqual(["Battlecard"]);
    expect(within(roles).queryByText("Webinar")).not.toBeInTheDocument();
    // It comes before the grid.
    const table = await board();
    expect(details!.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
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

  it("leaves a column with no approver and no file as plain text", async () => {
    openBoard();
    const table = await board();

    // The Webinar's asset type isn't defined yet: nothing to say, so its name and tooltip are unchanged.
    const webinar = within(table).getByRole("columnheader", { name: "Webinar" });
    expect(webinar).not.toHaveAttribute("title");
    expect(webinar).not.toHaveAttribute("aria-label");
    expect(webinar).toHaveTextContent("Webinar");
  });

  it("keeps the header text as it was", async () => {
    openBoard();
    const table = await board();
    const [, columns] = within(table).getAllByRole("row");

    expect(
      within(columns!)
        .getAllByRole("columnheader")
        .map((h) => h.textContent),
    ).toEqual(["BriefFoundation", "Battlecard", "Datasheet", "Webinar"]);
  });

  it("shows no list when no asset has an approver", async () => {
    const unapproved = {
      ...launchBoard,
      columns: launchBoard.columns.map((column) => ({ ...column, approver_roles: [] })),
    };
    openBoard({ world: launchWorld({ boards: { [launchFixture.id]: unapproved } }) });
    await board();

    expect(screen.queryByText("Who approves what")).not.toBeInTheDocument();
  });
});

describe("BoardTab: filters", () => {
  it("shows a chip for each status with the API's count", async () => {
    openBoard();
    await board();
    const chips = within(screen.getByRole("group", { name: "Filter by status" }));
    expect(chips.getAllByRole("button").map((chip) => chip.textContent)).toEqual([
      "All",
      "Not available: 2",
      "To draft: 2",
      "Drafting: 1",
      "Draft failed: 1",
      "Ready for review: 2",
      "Changes requested: 0",
      "Approved: 0",
      "Needs update: 0",
      "Approved, needs update: 0",
    ]);
    expect(chips.getByRole("button", { name: "All" })).toHaveAttribute("aria-pressed", "true");
  });

  it("keeps only the solutions that have a cell in that status", async () => {
    const { user } = openBoard();
    const table = await board();

    await user.click(screen.getByRole("button", { name: "Draft failed: 1" }));

    expect(screen.getByRole("button", { name: "Draft failed: 1" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(within(table).getAllByRole("rowheader")).toHaveLength(1);
    expect(within(table).getByRole("rowheader", { name: /Alpha two/ })).toBeInTheDocument();

    // Choosing the same chip again, or All, shows every solution.
    await user.click(screen.getByRole("button", { name: "Draft failed: 1" }));
    expect(within(table).getAllByRole("rowheader")).toHaveLength(3);
  });

  it("searches by solution name or Aha! reference, and says when nothing matches", async () => {
    const { user } = openBoard();
    const table = await board();
    const search = screen.getByRole("textbox", { name: "Search solutions" });

    await user.type(search, "beta");
    expect(within(table).getAllByRole("rowheader")).toHaveLength(1);
    await user.clear(search);
    await user.type(search, "alpha-2");
    expect(within(table).getByRole("rowheader", { name: /Alpha two/ })).toBeInTheDocument();
    await user.clear(search);
    await user.type(search, "zzz");
    expect(within(table).getByText("No solutions match these filters")).toBeInTheDocument();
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
      expect(
        within(rowOf(table, "Beta three")).getByRole("link", { name: "Drafting" }),
      ).toBeVisible(),
    );
    expect(
      within(rowOf(table, "Alpha two")).getByRole("link", { name: "Draft failed" }),
    ).toBeVisible();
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

    expect(within(table).queryByRole("rowheader", { name: /Alpha one/ })).not.toBeInTheDocument();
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
    const { user } = openBoard({ world: withReviews() });
    const table = await board();

    // One draft is ready and the person can decide on it. Alpha two's ready draft is someone else's.
    const mine = screen.getByRole("button", { name: "Ready for my review: 1" });
    expect(mine).toHaveAttribute("aria-pressed", "false");
    expect(within(table).getAllByRole("rowheader")).toHaveLength(3);

    await user.click(mine);

    expect(mine).toHaveAttribute("aria-pressed", "true");
    expect(within(table).getAllByRole("rowheader")).toHaveLength(1);
    expect(within(table).getByRole("rowheader", { name: /Alpha one/ })).toBeInTheDocument();
    await user.click(mine);
    expect(within(table).getAllByRole("rowheader")).toHaveLength(3);
  });

  it("combines with the status filter", async () => {
    const { user } = openBoard({ world: withReviews() });
    const table = await board();

    await user.click(screen.getByRole("button", { name: "Ready for my review: 1" }));
    await user.click(screen.getByRole("button", { name: "Changes requested: 1" }));

    // Alpha one has a draft to review but nothing sent back, and Alpha two the reverse: no solution has both.
    expect(within(table).queryAllByRole("rowheader")).toHaveLength(0);
    expect(within(table).getByText("No solutions match these filters")).toBeInTheDocument();
  });

  it("is off when nothing is waiting for the person", async () => {
    openBoard({ me: peytonMe });
    await board();

    // The fixture board has two ready drafts, and `can_review` is false on both.
    expect(screen.getByRole("button", { name: "Ready for my review: 0" })).toBeDisabled();
  });

  it("has a chip for the changes requested and for the approved drafts, with the API's counts", async () => {
    const { user } = openBoard({ world: withReviews() });
    const table = await board();

    expect(screen.getByRole("button", { name: "Approved: 1" })).toBeEnabled();
    await user.click(screen.getByRole("button", { name: "Changes requested: 1" }));

    expect(within(table).getAllByRole("rowheader")).toHaveLength(1);
    expect(within(table).getByRole("rowheader", { name: /Alpha two/ })).toBeInTheDocument();
  });

  it("names who approved or asked for changes in the cell's tooltip, and opens that draft", async () => {
    openBoard({ world: withReviews() });
    const table = await board();

    const approved = within(rowOf(table, "Alpha one")).getByRole("link", { name: /^Approved/ });
    expect(approved).toHaveAttribute(
      "title",
      expect.stringMatching(/^Approved, by Peyton Enablement, /),
    );
    expect(approved).toHaveAttribute("href", `/solutions/${ALPHA_ONE}?tab=drafts&asset=battlecard`);
    const sentBack = within(rowOf(table, "Alpha two")).getByRole("link", {
      name: /^Changes requested/,
    });
    expect(sentBack).toHaveAttribute(
      "title",
      expect.stringMatching(/^Changes requested, by Peyton Enablement, /),
    );
    // A draft nobody has decided on still names who wrote it.
    expect(
      within(rowOf(table, "Alpha one")).getByRole("link", { name: /^Ready for review, by Priya/ }),
    ).toBeInTheDocument();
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

  it("shows the API's label for each stale cell and a chip with its count", async () => {
    openBoard({ world: withStale() });
    const table = await board();

    const alphaOne = rowOf(table, "Alpha one");
    expect(within(alphaOne).getByRole("link", { name: /^Needs update/ })).toHaveAttribute(
      "href",
      `/solutions/${ALPHA_ONE}?tab=drafts&asset=brief`,
    );
    expect(within(alphaOne).getByRole("link", { name: /^Approved, needs update/ })).toBeVisible();
    expect(screen.getByRole("button", { name: "Needs update: 1" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Approved, needs update: 1" })).toBeEnabled();
  });

  it("keeps only the solutions with a stale draft when its chip is chosen", async () => {
    const { user } = openBoard({ world: withStale() });
    const table = await board();

    await user.click(screen.getByRole("button", { name: "Needs update: 1" }));

    expect(within(table).getAllByRole("rowheader")).toHaveLength(1);
    expect(within(table).getByRole("rowheader", { name: /Alpha one/ })).toBeInTheDocument();
  });

  it("does not count an approved draft that needs an update as done", async () => {
    openBoard({ world: withStale() });
    await board();

    // The API's `done` counts approved drafts only: the stale approval is not in it.
    expect(staleBoard.summary.done).toBe(0);
    expect(screen.getByRole("button", { name: "Approved: 0" })).toBeDisabled();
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
  const shownRows = (table: HTMLElement) =>
    within(table)
      .getAllByRole("rowheader")
      .map((header) => header.textContent);

  it("adds the severity to a stale cell, and says Deferred for one a person chose to wait on", async () => {
    openBoard({ world: freshWorld() });
    const table = await board();

    const alphaOne = rowOf(table, "Alpha one");
    expect(within(alphaOne).getByText("Needs update · Moderate")).toBeVisible();
    expect(within(alphaOne).getByText("Approved, needs update · Major")).toBeVisible();
    expect(within(alphaOne).getByText("Needs update · Minor")).toBeVisible();
    // Deferred keeps the severity: the update is waiting, not gone.
    const deferred = within(rowOf(table, "Alpha two")).getByText("Deferred · Minor");
    // The full account is in the name a screen reader reads and in the tooltip.
    const link = deferred.closest("a")!;
    expect(link).toHaveAccessibleName(/^Needs update, minor, deferred, changed by Priya/);
    expect(link).toHaveAttribute("title", expect.stringMatching(/^Needs update, minor, deferred/));
  });

  it("leaves a deferred draft out of a stale status, says so, and shows it under Deferred", async () => {
    const { user } = openBoard({ world: freshWorld() });
    const table = await board();
    // The API's count is for every draft with that status, a deferred one included.
    expect(screen.getByRole("button", { name: "Needs update: 3" })).toBeEnabled();

    await user.click(screen.getByRole("button", { name: "Needs update: 3" }));
    expect(shownRows(table)).toEqual([expect.stringContaining("Alpha one")]);
    expect(
      screen.getByText(
        "Drafts you deferred are not shown in this view. Select Deferred to see them.",
      ),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Deferred" }));
    expect(screen.getByRole("button", { name: "Deferred" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(shownRows(table)).toEqual([expect.stringContaining("Alpha two")]);
    expect(screen.queryByText(/Drafts you deferred are not shown/)).toBeNull();
  });

  it("has no Deferred chip while no draft is deferred", async () => {
    const stale = withCells(launchBoard, [
      boardCell(ALPHA_ONE, "brief", "needs_update", { severity: "minor" }),
    ]);
    openBoard({ world: launchWorld({ boards: { [launchFixture.id]: stale } }) });
    await board();

    expect(screen.getByRole("button", { name: "Needs update: 1" })).toBeEnabled();
    expect(screen.queryByRole("button", { name: "Deferred" })).toBeNull();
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
    await user.click(screen.getByRole("button", { name: "Deferred" }));
    expect(shownRows(table)).toEqual([expect.stringContaining("Alpha two")]);

    await user.click(within(group).getByRole("button", { name: "Any severity" }));
    await user.click(screen.getByRole("button", { name: "Deferred" }));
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
    await waitFor(() => expect(within(alphaOne).getAllByText("Drafting")).toHaveLength(2));
    expect(within(alphaOne).getByText("Needs update · Minor")).toBeVisible();
    expect(within(rowOf(table, "Alpha two")).getByText("Deferred · Minor")).toBeVisible();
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
