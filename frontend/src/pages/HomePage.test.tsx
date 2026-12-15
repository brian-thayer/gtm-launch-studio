import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { Me } from "@/api/types";
import {
  adminMe,
  boardCell,
  brandedTheme,
  launchBoard,
  launchDetailFixture,
  launchFixture,
  launchSolution,
  patternWarning,
  priyaMe,
  solutionFixture,
  viewerMe,
  withCells,
} from "@/test/fixtures";
import {
  brandingHandler,
  catalogHandlers,
  launchHandlers,
  launchWorld,
  sessionHandlers,
  type Call,
  type LaunchWorld,
} from "@/test/handlers";
import { renderApp } from "@/test/renderApp";
import { server } from "@/test/server";

/** Home for `me`, with the launch endpoints answering from `world` (the catalog too: a launch page needs it). */
function openHome(me: Me = priyaMe, world: LaunchWorld = launchWorld()) {
  const calls: Call[] = [];
  server.use(...sessionHandlers({ me }), ...catalogHandlers(), ...launchHandlers(world, calls));
  return { ...renderApp("/"), calls, world };
}

describe("HomePage", () => {
  it("welcomes the user by name", async () => {
    server.use(...sessionHandlers({ me: adminMe }));
    renderApp("/");
    expect(
      await screen.findByRole("heading", { level: 1, name: `Welcome, ${adminMe.display_name}` }),
    ).toBeInTheDocument();
  });

  it("shows API: OK once the health check succeeds", async () => {
    server.use(...sessionHandlers({ me: adminMe }));
    renderApp("/");
    expect(await screen.findByText("API: OK")).toBeInTheDocument();
  });

  it.each([
    ["the request fails", http.get("*/api/health", () => HttpResponse.error())],
    [
      "the API answers with an error",
      http.get("*/api/health", () => HttpResponse.json({ detail: "down" }, { status: 503 })),
    ],
  ])("shows API: not available when %s", async (_, handler) => {
    server.use(handler, ...sessionHandlers({ me: adminMe }));
    renderApp("/");
    expect(await screen.findByText("API: not available")).toBeInTheDocument();
  });

  it("links to the areas the user may open, and only those", async () => {
    server.use(...sessionHandlers({ me: viewerMe }));
    renderApp("/");
    expect(await screen.findByRole("link", { name: "Open the catalog" })).toHaveAttribute(
      "href",
      "/catalog",
    );
    expect(screen.queryByRole("link", { name: "Open activity" })).not.toBeInTheDocument();
  });

  it("keeps Solutions in the sidebar and puts the launches before the catalog", async () => {
    openHome(viewerMe);

    const list = await screen.findByRole("list", { name: "Launches" });
    expect(
      list.compareDocumentPosition(screen.getByRole("link", { name: "Open the catalog" })),
    ).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    expect(
      within(screen.getByRole("navigation", { name: "Main" })).getByRole("link", {
        name: "Solutions",
      }),
    ).toHaveAttribute("href", "/solutions");
  });

  it("shows the catalog's pictograms when it has them, and plain icons otherwise", async () => {
    server.use(brandingHandler(brandedTheme), ...sessionHandlers({ me: adminMe }));
    const { container } = renderApp("/");
    await screen.findByRole("heading", { level: 1 });
    // `welcome` and `catalog` are mapped; `activity` isn't, so it falls back. All are decorative.
    await expect.poll(() => container.querySelector('img[data-slot="welcome"]')).not.toBeNull();
    expect(container.querySelector('img[data-slot="catalog"]')).toHaveAttribute(
      "src",
      brandedTheme.icons.catalog,
    );
    expect(container.querySelector('img[data-slot="activity"]')).toBeNull();
    expect(container.querySelector('span[data-slot="activity"]')).toHaveAttribute("aria-hidden");
    for (const img of container.querySelectorAll("img")) expect(img).toHaveAttribute("alt", "");
  });

  describe("your launches", () => {
    it("shows each launch with its target date, solution count and a link to its page", async () => {
      openHome();

      const list = await screen.findByRole("list", { name: "Launches" });
      // The cards hold lists of their own (the readiness legend), so take the dashboard list's own items.
      const [first, second] = Array.from(list.children) as HTMLElement[];
      expect(within(first!).getByRole("link", { name: "R1.2027" })).toHaveAttribute(
        "href",
        `/launches/${launchFixture.id}`,
      );
      expect(first).toHaveTextContent("Target date: 1 Mar 2027");
      expect(first).toHaveTextContent("The first release of 2027");
      expect(second).toHaveTextContent("Target date: (None)");
      expect(second).toHaveTextContent("Description not provided");
      // The counts come from the solutions list, which loads after the launches.
      await waitFor(() => expect(first).toHaveTextContent("1 solution"));
      expect(second).toHaveTextContent("0 solutions");
    });

    it("shows each launch's readiness: a headline, a legend with a count per status, and a bar", async () => {
      openHome();

      const list = await screen.findByRole("list", { name: "Launches" });
      const [first, second] = Array.from(list.children) as HTMLElement[];
      // The numbers are the API's: 6 plannable cells, none approved yet.
      expect(first).toHaveTextContent("0/6 assets done");
      const legend = within(first!).getByRole("list", { name: "Assets by status" });
      expect(
        within(legend)
          .getAllByRole("listitem")
          .map((item) => item.textContent),
      ).toEqual(["To draft: 2", "Drafting: 1", "Draft failed: 1", "Ready for review: 2"]);
      // The bar has a segment per status that has cells, in the API's order and in proportion to its count,
      // and it is hidden from a screen reader: the text above says the same.
      const bar = first!.querySelector("[aria-hidden='true'].flex.h-2");
      expect(bar).not.toBeNull();
      const segments = Array.from(bar!.querySelectorAll<HTMLElement>("[data-status]"));
      expect(segments.map((segment) => segment.dataset.status)).toEqual([
        "to_draft",
        "drafting",
        "draft_failed",
        "ready_for_review",
      ]);
      expect(segments.map((segment) => segment.style.flexGrow)).toEqual(["2", "1", "1", "2"]);
      // A launch with nothing planned says so, with no legend.
      expect(second).toHaveTextContent("No assets planned yet");
      expect(within(second!).queryByRole("list", { name: "Assets by status" })).toBeNull();
    });

    it("says how many drafts wait for the person's review, from the API's count", async () => {
      const world = launchWorld();
      world.boards[launchFixture.id] = withCells(launchBoard, [
        boardCell(launchSolution.id, "brief", "ready_for_review", { can_review: true }),
        boardCell(launchSolution.id, "battlecard", "ready_for_review", { can_review: true }),
        boardCell(launchSolution.id, "datasheet", "ready_for_review"),
      ]);
      openHome(priyaMe, world);

      const list = await screen.findByRole("list", { name: "Launches" });
      const [first, second] = Array.from(list.children) as HTMLElement[];
      // Two of the three ready drafts are Priya's to review. A launch with none waiting has no such line.
      expect(first).toHaveTextContent("Waiting for your review: 2");
      expect(second).not.toHaveTextContent("Waiting for your review");
    });

    it("counts approved drafts as done", async () => {
      const world = launchWorld();
      world.boards[launchFixture.id] = withCells(launchBoard, [
        boardCell(launchSolution.id, "brief", "approved"),
        boardCell(launchSolution.id, "battlecard", "ready_for_review"),
      ]);
      openHome(priyaMe, world);

      expect(await screen.findByText("1/2 assets done")).toBeInTheDocument();
      expect(screen.getByRole("list", { name: "Assets by status" })).toHaveTextContent(
        "Approved: 1",
      );
    });

    it("reads the readiness again on every visit to Home", async () => {
      const world = launchWorld();
      const { router } = openHome(priyaMe, world);
      await screen.findByRole("list", { name: "Launches" });

      await router.navigate({ to: "/catalog" });
      world.boards[launchFixture.id] = withCells(launchBoard, [
        boardCell(launchSolution.id, "brief", "ready_for_review"),
      ]);
      await router.navigate({ to: "/" });

      expect(await screen.findByText("0/1 assets done")).toBeInTheDocument();
    });

    it("badges a launch whose name the API warned about, with the API's own text", async () => {
      const world = launchWorld();
      world.details[launchFixture.id] = {
        ...launchDetailFixture,
        name_warnings: [patternWarning],
      };
      openHome(priyaMe, world);

      const list = await screen.findByRole("list", { name: "Launches" });
      const [first, second] = within(list).getAllByRole("listitem");
      expect(await within(first!).findByText("Naming warning")).toBeInTheDocument();
      expect(within(first!).getByText(patternWarning.message)).toBeInTheDocument();
      expect(within(second!).queryByText("Naming warning")).not.toBeInTheDocument();
    });

    it("shows a Not in a launch card only while solutions have no launch", async () => {
      const world = launchWorld({
        solutions: [launchSolution, { ...solutionFixture, id: "loose", launch_id: null }],
      });
      openHome(priyaMe, world);

      const heading = await screen.findByRole("heading", { name: "Not in a launch" });
      const card = heading.closest("[data-slot=card]") as HTMLElement;
      expect(card).toHaveTextContent("1 solution not in a launch");
      expect(within(card).getByRole("link", { name: "Open solutions" })).toHaveAttribute(
        "href",
        "/solutions",
      );
    });

    it("has no Not in a launch card when every solution is in a launch", async () => {
      openHome();

      await screen.findByRole("list", { name: "Launches" });
      await waitFor(() =>
        expect(screen.getByRole("list", { name: "Launches" })).toHaveTextContent("1 solution"),
      );
      expect(screen.queryByRole("heading", { name: "Not in a launch" })).not.toBeInTheDocument();
    });

    it("shows an empty state with a Create launch action to a user who can write", async () => {
      openHome(priyaMe, launchWorld({ launches: [], solutions: [] }));

      expect(await screen.findByRole("heading", { name: "No launches yet" })).toBeInTheDocument();
      expect(
        screen.getByText("Create a launch or import an Aha! export to start."),
      ).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Create launch" })).toBeEnabled();
    });

    it("tells a user who can't write that launches appear once someone creates one, and offers no create action", async () => {
      openHome(viewerMe, launchWorld({ launches: [], solutions: [] }));

      expect(
        await screen.findByText(/Launches appear here once someone creates one\./),
      ).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Create launch" })).not.toBeInTheDocument();
    });

    it("disables Create launch for a reader and says why", async () => {
      openHome(viewerMe);

      const button = await screen.findByRole("button", { name: "Create launch" });
      expect(button).toBeDisabled();
      const note = screen.getByText(/You can read launches but not create them/);
      expect(button).toHaveAccessibleDescription(note.textContent ?? "");
    });

    it("shows no launches section to a user without solution:read", async () => {
      const noRead: Me = { ...viewerMe, permissions: ["catalog:read"] };
      openHome(noRead);

      expect(await screen.findByRole("link", { name: "Open the catalog" })).toBeInTheDocument();
      expect(screen.queryByRole("heading", { name: "Launches" })).not.toBeInTheDocument();
    });
  });

  describe("Create launch", () => {
    async function openDialog(world = launchWorld()) {
      const home = openHome(priyaMe, world);
      await home.user.click(await screen.findByRole("button", { name: "Create launch" }));
      const dialog = await screen.findByRole("dialog", { name: "Create launch" });
      const name = within(dialog).getByRole("textbox", { name: "Name" });
      await waitFor(() => expect(name).toHaveFocus());
      return { ...home, dialog, name };
    }

    it("creates a launch with a conforming name and opens its page", async () => {
      const { user, dialog, name, calls, router } = await openDialog();

      await user.type(name, "  R3.2027 ");
      await user.type(within(dialog).getByLabelText("Target date"), "2027-09-15");
      await user.type(within(dialog).getByRole("textbox", { name: "Description" }), "Autumn");
      await user.click(within(dialog).getByRole("button", { name: "Create launch" }));

      await waitFor(() => expect(router.state.location.pathname).toBe("/launches/new-launch"));
      expect(calls).toContainEqual({
        method: "POST",
        path: "/api/launches",
        body: { name: "R3.2027", description: "Autumn", target_date: "2027-09-15" },
      });
      expect(await screen.findByRole("heading", { level: 1, name: "R3.2027" })).toBeInTheDocument();
    });

    it("shows the API's naming warning, still creates the launch, and links to it", async () => {
      const world = launchWorld({ createWarnings: [patternWarning] });
      const { user, dialog, name, calls } = await openDialog(world);

      await user.type(name, "WF-R-5 2027 R!");
      await user.click(within(dialog).getByRole("button", { name: "Create launch" }));

      const created = await screen.findByRole("dialog", { name: "Launch created" });
      expect(within(created).getByText(patternWarning.message)).toBeInTheDocument();
      expect(calls).toContainEqual({
        method: "POST",
        path: "/api/launches",
        body: { name: "WF-R-5 2027 R!", description: null, target_date: null },
      });
      // The new launch is on the dashboard behind the dialog, and the link opens it.
      await user.click(within(created).getByRole("link", { name: "Open launch" }));
      expect(
        await screen.findByRole("heading", { level: 1, name: "WF-R-5 2027 R!" }),
      ).toBeInTheDocument();
      expect(screen.getByRole("heading", { name: "Naming warning" })).toBeInTheDocument();
    });

    it("stays open on the warning when the first launch replaces the empty state", async () => {
      // The empty state's button and the header's are different elements: the dialog must outlive the swap.
      const home = openHome(
        priyaMe,
        launchWorld({ launches: [], solutions: [], createWarnings: [patternWarning] }),
      );
      await home.user.click(await screen.findByRole("button", { name: "Create launch" }));
      const dialog = await screen.findByRole("dialog", { name: "Create launch" });
      await home.user.type(within(dialog).getByRole("textbox", { name: "Name" }), "First one");
      await home.user.click(within(dialog).getByRole("button", { name: "Create launch" }));

      const created = await screen.findByRole("dialog", { name: "Launch created" });
      expect(within(created).getByText(patternWarning.message)).toBeInTheDocument();
      // The list behind it has replaced the empty state.
      expect(await screen.findByRole("list", { name: "Launches", hidden: true })).toHaveTextContent(
        "First one",
      );
      expect(screen.getByRole("dialog", { name: "Launch created" })).toBeInTheDocument();
    });

    it("asks for a name before it calls the API", async () => {
      const { user, dialog, calls } = await openDialog();

      await user.click(within(dialog).getByRole("button", { name: "Create launch" }));

      expect(await within(dialog).findByText("Name is required")).toBeInTheDocument();
      expect(calls).toHaveLength(0);
    });

    it("says so when another launch has the name", async () => {
      const { user, dialog, name } = await openDialog();

      await user.type(name, "R1.2027");
      await user.click(within(dialog).getByRole("button", { name: "Create launch" }));

      expect(await within(dialog).findByRole("alert")).toHaveTextContent(
        "Could not create launch. A launch with this name already exists.",
      );
    });

    it("returns focus to the button that opened it when cancelled", async () => {
      const { user, dialog } = await openDialog();

      await user.click(within(dialog).getByRole("button", { name: "Cancel" }));

      await waitFor(() =>
        expect(screen.getByRole("button", { name: "Create launch" })).toHaveFocus(),
      );
    });
  });
});
