import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse, type HttpHandler } from "msw";
import { describe, expect, it } from "vitest";
import type { Me } from "@/api/types";
import {
  activityEvent,
  adminMe,
  emptyBoard,
  launchDetailFixture,
  launchFixture,
  launchSolution,
  otherLaunchFixture,
  peytonMe,
  patternWarning,
  priyaMe,
  solutionFixture,
  viewerMe,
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

const LAUNCH_PATH = `/launches/${launchFixture.id}`;
const elsewhere = {
  ...solutionFixture,
  id: "elsewhere",
  name: "Elsewhere",
  launch_id: otherLaunchFixture.id,
};
const loose = { ...solutionFixture, id: "loose", name: "Loose", launch_id: null };

/** The launch page at `path` as `me`, with the launch endpoints answering from `world`. */
function openLaunch({
  path = `${LAUNCH_PATH}?tab=solutions`,
  me = priyaMe,
  world = launchWorld(),
  extra = [],
}: { path?: string; me?: Me; world?: LaunchWorld; extra?: HttpHandler[] } = {}) {
  const calls: Call[] = [];
  server.use(
    ...sessionHandlers({ me }),
    ...catalogHandlers(),
    ...launchHandlers(world, calls),
    ...extra,
  );
  return { ...renderApp(path), calls, world };
}

/** The note the owner-only controls point at, for a person who can't use them. */
const manageNote = () => screen.getByText(/Only a launch owner or an administrator can rename/);

describe("LaunchPage", () => {
  it("shows the launch, its target date and a way back to the launches", async () => {
    openLaunch();

    expect(await screen.findByRole("heading", { level: 1, name: "R1.2027" })).toBeInTheDocument();
    expect(screen.getByText("The first release of 2027")).toBeInTheDocument();
    expect(screen.getByText("Target date: 1 Mar 2027")).toBeInTheDocument();
    // "Launches > R1.2027": the first item goes to the launches (Home), the last is the page itself.
    const crumbs = screen.getByRole("navigation", { name: "Breadcrumb" });
    expect(within(crumbs).getByRole("link", { name: "Launches" })).toHaveAttribute("href", "/");
    expect(within(crumbs).getByText("R1.2027")).toHaveAttribute("aria-current", "page");
    expect(within(crumbs).getAllByRole("listitem", { hidden: false })).toHaveLength(2);
  });

  it("opens on the Board and keeps the open tab in the URL", async () => {
    const { user, router } = openLaunch({ path: LAUNCH_PATH });
    const board = await screen.findByRole("tab", { name: "Board" });
    expect(board).toHaveAttribute("aria-selected", "true");

    await user.click(screen.getByRole("tab", { name: "Team" }));

    expect(router.state.location.search).toEqual({ tab: "team" });
    expect(await screen.findByRole("heading", { name: "Members" })).toBeInTheDocument();
  });

  it("opens the tab the URL names, and drops one it doesn't know", async () => {
    openLaunch({ path: `${LAUNCH_PATH}?tab=team` });
    expect(await screen.findByRole("heading", { name: "Members" })).toBeInTheDocument();
  });

  it("falls back to the Board for an unknown tab", async () => {
    const { router } = openLaunch({ path: `${LAUNCH_PATH}?tab=nonsense` });
    expect(await screen.findByRole("tab", { name: "Board", selected: true })).toBeVisible();
    expect(router.state.location.search).toEqual({});
  });

  it("says Launch not found when the API answers 404, with a way home", async () => {
    // Only an unknown launch is a 404: every signed-in person can open every launch (ADR-0011).
    openLaunch({ me: viewerMe, world: launchWorld({ details: {} }) });

    expect(await screen.findByRole("heading", { name: "Launch not found" })).toBeInTheDocument();
    expect(screen.getByText(/Check the address/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open Home" })).toHaveAttribute("href", "/");
    expect(screen.queryByRole("heading", { name: "R1.2027" })).not.toBeInTheDocument();
  });

  it("shows the API's naming warning on the page", async () => {
    const world = launchWorld();
    world.details[launchFixture.id] = { ...launchDetailFixture, name_warnings: [patternWarning] };
    openLaunch({ world });

    expect(await screen.findByRole("heading", { name: "Naming warning" })).toBeInTheDocument();
    expect(screen.getByText(patternWarning.message)).toBeInTheDocument();
  });
});

describe("Solutions tab", () => {
  const worldWithOthers = () => launchWorld({ solutions: [launchSolution, elsewhere, loose] });

  it("lists only this launch's solutions, with tier, Aha! reference and last updated", async () => {
    openLaunch({ world: worldWithOthers() });

    const table = await screen.findByRole("table", { name: "Solutions in this launch" });
    const rows = within(table).getAllByRole("row");
    expect(rows).toHaveLength(2); // the header and the one solution
    const row = rows[1]!;
    expect(within(row).getByRole("link", { name: "Widget launch" })).toHaveAttribute(
      "href",
      `/solutions/${solutionFixture.id}`,
    );
    await waitFor(() =>
      expect(
        within(row).getByRole("combobox", { name: "Select a tier for Widget launch" }),
      ).toHaveValue("tier_big"),
    );
    expect(within(row).getAllByRole("cell")[2]).toHaveTextContent("(None)"); // the Aha! reference
    expect(within(table).getByRole("columnheader", { name: "Last updated" })).toBeInTheDocument();
    expect(screen.queryByText("Elsewhere")).not.toBeInTheDocument();
    expect(screen.queryByText("Loose")).not.toBeInTheDocument();
  });

  it("sets a tier with the same call as the Plan tab, and only when asked", async () => {
    const { user, calls } = openLaunch();
    const select = await screen.findByRole("combobox", { name: "Select a tier for Widget launch" });
    await waitFor(() =>
      expect(within(select).getByRole("option", { name: "Small" })).toBeInTheDocument(),
    );
    const set = screen.getByRole("button", { name: "Set tier for Widget launch" });
    expect(set).toBeDisabled();

    await user.selectOptions(select, "Small");
    // Choosing a tier sends nothing: the button does.
    expect(calls).toHaveLength(0);
    await user.click(set);

    expect(await screen.findByText("Tier set to Small")).toBeInTheDocument();
    expect(calls).toContainEqual({
      method: "PUT",
      path: `/api/solutions/${solutionFixture.id}/tier`,
      body: { tier_key: "tier_small" },
    });
  });

  it("shows an empty state with a Create solution action", async () => {
    openLaunch({ world: launchWorld({ solutions: [] }) });

    expect(
      await screen.findByRole("heading", { name: "No solutions in this launch yet" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Create solution" })).toBeEnabled();
  });

  // An empty launch is the case that matters: the first solution swaps the empty state for the table.
  it("creates the first solution inside the launch and opens it", async () => {
    const { user, calls, router } = openLaunch({
      world: launchWorld({ solutions: [] }),
      extra: solutionHandlers(
        solutionWorld({ solution: { ...solutionFixture, id: "new-solution" } }),
      ),
    });

    await user.click(await screen.findByRole("button", { name: "Create solution" }));
    const dialog = await screen.findByRole("dialog", { name: "Create solution" });
    await user.type(within(dialog).getByRole("textbox", { name: "Name" }), " Gadget ");
    await user.click(within(dialog).getByRole("button", { name: "Create solution" }));

    await waitFor(() => expect(router.state.location.pathname).toBe("/solutions/new-solution"));
    expect(calls).toContainEqual({
      method: "POST",
      path: `/api/launches/${launchFixture.id}/solutions`,
      body: { name: "Gadget" },
    });
  });

  describe("Move to launch", () => {
    async function openMove(world = worldWithOthers()) {
      const opened = openLaunch({ world });
      const button = await screen.findByRole("button", {
        name: "Move to launch for Widget launch",
      });
      await opened.user.click(button);
      const dialog = await screen.findByRole("dialog", { name: "Move to launch" });
      return { ...opened, button, dialog };
    }

    it("offers the user's other launches and moves the solution there", async () => {
      const { user, calls, dialog } = await openMove();

      const select = within(dialog).getByRole("combobox", { name: "Select a launch" });
      // This launch is not a choice: the solution is already in it.
      expect(
        within(select)
          .getAllByRole("option")
          .map((o) => o.textContent),
      ).toEqual(["(None)", "R2.2027"]);
      expect(within(dialog).getByRole("button", { name: "Move to launch" })).toBeDisabled();
      await user.selectOptions(select, "R2.2027");
      await user.click(within(dialog).getByRole("button", { name: "Move to launch" }));

      expect(await screen.findByText("Widget launch moved to R2.2027")).toBeInTheDocument();
      expect(calls).toContainEqual({
        method: "PUT",
        path: `/api/solutions/${solutionFixture.id}/launch`,
        body: { launch_id: otherLaunchFixture.id },
      });
      // The row has left this launch, so focus lands on the Solutions heading.
      expect(
        screen.queryByRole("table", { name: "Solutions in this launch" }),
      ).not.toBeInTheDocument();
      await waitFor(() => expect(screen.getByRole("heading", { name: "Solutions" })).toHaveFocus());
    });

    it("returns focus to the button that opened it when cancelled", async () => {
      const { user, dialog, button } = await openMove();

      await user.click(within(dialog).getByRole("button", { name: "Cancel" }));

      await waitFor(() => expect(button).toHaveFocus());
    });

    it("gives the API's reason when the move is refused", async () => {
      const { user, dialog } = await openMove();
      server.use(
        http.put("*/api/solutions/:id/launch", () =>
          HttpResponse.json(
            { detail: "you are not an owner of the launch it would enter" },
            { status: 403 },
          ),
        ),
      );

      await user.selectOptions(
        within(dialog).getByRole("combobox", { name: "Select a launch" }),
        "R2.2027",
      );
      await user.click(within(dialog).getByRole("button", { name: "Move to launch" }));

      expect(await within(dialog).findByRole("alert")).toHaveTextContent(
        "Could not move solution. You are not an owner of the launch it would enter.",
      );
    });

    it("says so when there is no other launch", async () => {
      const { dialog } = await openMove(
        launchWorld({ launches: [launchFixture], solutions: [launchSolution] }),
      );

      expect(
        await within(dialog).findByText(
          "There is no other launch to move it to. Create a launch first.",
        ),
      ).toBeInTheDocument();
      expect(within(dialog).queryByRole("combobox")).not.toBeInTheDocument();
    });
  });
});

describe("who can do what", () => {
  it("lets an owner use every control", async () => {
    openLaunch();

    expect(await screen.findByRole("button", { name: "Rename launch" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Archive launch" })).toBeEnabled();
    expect(
      await screen.findByRole("button", { name: "Move to launch for Widget launch" }),
    ).toBeEnabled();
    expect(screen.queryByText(/Only a launch owner or an administrator/)).not.toBeInTheDocument();
  });

  it("lets an administrator who isn't a member use every control", async () => {
    openLaunch({ me: adminMe });

    expect(await screen.findByRole("button", { name: "Rename launch" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Archive launch" })).toBeEnabled();
  });

  it("disables the owner-only controls for a member, and points them at one note", async () => {
    const { user } = openLaunch({ me: peytonMe });

    const rename = await screen.findByRole("button", { name: "Rename launch" });
    const note = manageNote();
    for (const control of [
      rename,
      screen.getByRole("button", { name: "Archive launch" }),
      await screen.findByRole("button", { name: "Move to launch for Widget launch" }),
    ]) {
      expect(control).toBeDisabled();
      expect(control).toHaveAccessibleDescription(note.textContent ?? "");
    }
    // Working on the launch's solutions is not owner-only: a member sets tiers and creates solutions.
    expect(screen.getByRole("button", { name: "Create solution" })).toBeEnabled();

    await user.click(screen.getByRole("tab", { name: "Team" }));
    expect(
      await screen.findByRole("button", { name: "Remove member Peyton Enablement" }),
    ).toBeDisabled();
    expect(screen.getByRole("combobox", { name: "Select a person" })).toBeDisabled();
    expect(screen.getByRole("combobox", { name: "Role in this launch" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Add member" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Remove Aha! launch name R1 2027" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Add member" })).toHaveAccessibleDescription(
      note.textContent ?? "",
    );
  });

  it("disables changing a solution for a reader, with a note", async () => {
    openLaunch({ me: viewerMe });

    const select = await screen.findByRole("combobox", { name: "Select a tier for Widget launch" });
    const note = screen.getByText(/You can read this launch's solutions but not change them/);
    expect(select).toBeDisabled();
    expect(select).toHaveAccessibleDescription(note.textContent ?? "");
    expect(screen.getByRole("button", { name: "Create solution" })).toBeDisabled();
  });
});

describe("Team tab", () => {
  const openTeam = (options: Parameters<typeof openLaunch>[0] = {}) =>
    openLaunch({ path: `${LAUNCH_PATH}?tab=team`, ...options });

  it("lists the members with their roles and an Owner badge", async () => {
    openTeam();

    const table = await screen.findByRole("table", { name: "Members" });
    const [, priya, peyton] = within(table).getAllByRole("row");
    expect(priya).toHaveTextContent("Priya Marketing");
    expect(within(priya!).getByText("Owner")).toBeInTheDocument();
    expect(within(priya!).getByText("Product marketing")).toBeInTheDocument();
    expect(peyton).toHaveTextContent("Peyton Enablement");
    expect(within(peyton!).queryByText("Owner")).not.toBeInTheDocument();
  });

  describe("Approver coverage", () => {
    it("lists who can approve each asset and flags the one no member can approve", async () => {
      openTeam();

      const table = await screen.findByRole("table", { name: "Approver coverage" });
      const brief = within(table).getByRole("row", { name: /Brief/ });
      expect(within(brief).getByText("Product marketing")).toBeInTheDocument();
      expect(within(brief).getByText("A member can approve")).toBeInTheDocument();
      const datasheet = within(table).getByRole("row", { name: /Datasheet/ });
      expect(within(datasheet).getByText("Enablement")).toBeInTheDocument();
      const battlecard = within(table).getByRole("row", { name: /Battlecard/ });
      expect(within(battlecard).getByText("Operations")).toBeInTheDocument();
      expect(within(battlecard).getByText("No member can approve Battlecard")).toBeInTheDocument();
      expect(within(brief).queryByText(/No member can approve/)).not.toBeInTheDocument();
    });

    it("takes an owner to the Add member field from a flagged asset", async () => {
      const { user } = openTeam();

      await user.click(await screen.findByRole("button", { name: "Add member for Battlecard" }));

      expect(screen.getByRole("combobox", { name: "Select a person" })).toHaveFocus();
    });

    it("disables the shortcut for a member who can't add people, and says why", async () => {
      openTeam({ me: peytonMe });

      const button = await screen.findByRole("button", { name: "Add member for Battlecard" });
      expect(button).toBeDisabled();
      expect(button).toHaveAccessibleDescription(/Only a launch owner or an administrator/);
    });

    it("says so when nothing is planned", async () => {
      const world = launchWorld({ boards: { [launchFixture.id]: emptyBoard } });
      openTeam({ world });

      expect(
        await screen.findByText("No assets are planned yet, so nothing needs an approver."),
      ).toBeInTheDocument();
    });
  });

  describe("Add member", () => {
    it("finds a person by name, adds them as an owner and clears the picker", async () => {
      const { user, calls } = openTeam();
      const search = await screen.findByRole("combobox", { name: "Select a person" });

      await user.click(search);
      // Peyton is already a member, so only Casey is offered.
      const list = await screen.findByRole("listbox", { name: "People" });
      expect(await within(list).findAllByRole("option")).toHaveLength(1);
      await user.type(search, "cas");
      await user.click(await screen.findByRole("option", { name: /Casey Colleague/ }));
      expect(search).toHaveValue("Casey Colleague");
      await user.selectOptions(
        screen.getByRole("combobox", { name: "Role in this launch" }),
        "Owner",
      );
      await user.click(screen.getByRole("button", { name: "Add member" }));

      expect(await screen.findByText("Casey Colleague added")).toBeInTheDocument();
      expect(calls).toContainEqual({
        method: "POST",
        path: `/api/launches/${launchFixture.id}/members`,
        body: { user_id: "00000000-0000-4000-8000-000000000005", role: "owner" },
      });
      expect(calls).toContainEqual({ method: "GET", path: "/api/users", body: { q: "cas" } });
      const table = screen.getByRole("table", { name: "Members" });
      expect(within(table).getByText("Casey Colleague")).toBeInTheDocument();
      expect(screen.getByRole("combobox", { name: "Select a person" })).toHaveValue("");
      expect(screen.getByRole("button", { name: "Add member" })).toBeDisabled();
    });

    it("picks with the keyboard: arrows move, Enter chooses, Escape closes", async () => {
      const { user } = openTeam({
        world: launchWorld({
          users: [
            ...launchWorld().users,
            {
              id: "00000000-0000-4000-8000-000000000006",
              display_name: "Sam Specialist",
              role_labels: ["Enablement"],
              email: null,
            },
          ],
        }),
      });
      const search = await screen.findByRole("combobox", { name: "Select a person" });

      await user.click(search);
      await screen.findByRole("option", { name: /Sam Specialist/ });
      expect(search).toHaveAttribute("aria-expanded", "true");
      const [casey, sam] = screen.getAllByRole("option");
      expect(casey).toHaveAttribute("aria-selected", "true");
      await user.keyboard("{ArrowDown}");
      expect(sam).toHaveAttribute("aria-selected", "true");
      expect(search).toHaveAttribute("aria-activedescendant", sam!.id);
      await user.keyboard("{Enter}");

      expect(search).toHaveValue("Sam Specialist");
      expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Add member" })).toBeEnabled();

      // Editing the name drops the pick, so the button can't add someone the box no longer names.
      await user.type(search, "x");
      expect(screen.getByRole("button", { name: "Add member" })).toBeDisabled();
      await user.keyboard("{Escape}");
      expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    });

    it("says when nobody matches", async () => {
      const { user } = openTeam();
      const search = await screen.findByRole("combobox", { name: "Select a person" });

      await user.type(search, "zzz");

      expect(await screen.findByText("No people found")).toBeInTheDocument();
    });

    it("gives the API's reason when adding is refused", async () => {
      const { user } = openTeam();
      server.use(
        http.post("*/api/launches/:id/members", () =>
          HttpResponse.json({ detail: "no such user" }, { status: 422 }),
        ),
      );
      await user.click(await screen.findByRole("combobox", { name: "Select a person" }));
      await user.click(await screen.findByRole("option", { name: /Casey/ }));
      await user.click(screen.getByRole("button", { name: "Add member" }));

      expect(await screen.findByRole("alert")).toHaveTextContent(
        "Could not add member. No such user.",
      );
    });
  });

  describe("Remove member", () => {
    it("asks first, then removes the person and moves focus to the Members heading", async () => {
      const { user, calls } = openTeam();

      await user.click(
        await screen.findByRole("button", { name: "Remove member Peyton Enablement" }),
      );
      const dialog = await screen.findByRole("dialog", { name: "Remove member?" });
      expect(dialog).toHaveTextContent(
        "Peyton Enablement leaves the team of this launch. They can still open it and work on its solutions.",
      );
      expect(calls).toHaveLength(0);
      await user.click(within(dialog).getByRole("button", { name: "Remove member" }));

      expect(await screen.findByText("Member removed")).toBeInTheDocument();
      expect(calls).toContainEqual({
        method: "DELETE",
        path: `/api/launches/${launchFixture.id}/members/${peytonMe.id}`,
        body: undefined,
      });
      expect(
        screen.queryByRole("button", { name: "Remove member Peyton Enablement" }),
      ).not.toBeInTheDocument();
      await waitFor(() => expect(screen.getByRole("heading", { name: "Members" })).toHaveFocus());
    });

    it("returns focus to the button that opened it when cancelled", async () => {
      const { user } = openTeam();
      const button = await screen.findByRole("button", { name: "Remove member Peyton Enablement" });

      await user.click(button);
      await user.click(
        within(await screen.findByRole("dialog", { name: "Remove member?" })).getByRole("button", {
          name: "Cancel",
        }),
      );

      await waitFor(() => expect(button).toHaveFocus());
    });

    it("gives the API's reason when the last owner is removed", async () => {
      const { user } = openTeam();

      await user.click(
        await screen.findByRole("button", { name: "Remove member Priya Marketing" }),
      );
      const dialog = await screen.findByRole("dialog", { name: "Remove member?" });
      await user.click(within(dialog).getByRole("button", { name: "Remove member" }));

      expect(await within(dialog).findByRole("alert")).toHaveTextContent(
        "Could not remove member. The last owner can't be removed: make someone else an owner first.",
      );
      // The dialog is still open, so the page behind it is hidden from the accessibility tree.
      expect(screen.getByRole("table", { name: "Members", hidden: true })).toHaveTextContent(
        "Priya Marketing",
      );
    });
  });

  describe("Aha! launch names", () => {
    it("lists the saved names and removes one", async () => {
      const { user, calls } = openTeam();

      const list = await screen.findByRole("list", { name: "Aha! launch names" });
      expect(within(list).getByText("R1 2027")).toBeInTheDocument();
      await user.click(screen.getByRole("button", { name: "Remove Aha! launch name R1 2027" }));

      expect(await screen.findByText("Aha! launch name removed")).toBeInTheDocument();
      expect(calls).toContainEqual({
        method: "DELETE",
        path: `/api/launches/${launchFixture.id}/aliases/alias-1`,
        body: undefined,
      });
      expect(screen.getByText("No Aha! launch names yet")).toBeInTheDocument();
    });
  });
});

describe("Activity tab", () => {
  const openActivity = (world = launchWorld()) =>
    openLaunch({ path: `${LAUNCH_PATH}?tab=activity`, world });

  it("lists what happened in the launch, with no filters", async () => {
    const world = launchWorld({
      activity: [
        activityEvent(0, {
          action: "generation.requested_for_launch",
          entity_type: "launch",
          actor_display: "Priya Marketing",
        }),
        activityEvent(1, { action: "launch.created", entity_type: "launch" }),
      ],
    });
    openActivity(world);

    expect(await screen.findByRole("heading", { name: "Activity", level: 2 })).toBeInTheDocument();
    expect(await screen.findByText("generation.requested_for_launch")).toBeInTheDocument();
    expect(screen.getByText("launch.created")).toBeInTheDocument();
    // The launch's endpoint takes only a cursor, so the feed offers no filters.
    expect(screen.queryByRole("form", { name: "Filters" })).not.toBeInTheDocument();
  });

  it("says when there is no activity yet", async () => {
    openActivity();
    expect(await screen.findByText("No activity yet")).toBeInTheDocument();
  });
});

describe("Rename and archive", () => {
  it("renames the launch from its current name", async () => {
    const { user, calls } = openLaunch();

    await user.click(await screen.findByRole("button", { name: "Rename launch" }));
    const dialog = await screen.findByRole("dialog", { name: "Rename launch" });
    const name = within(dialog).getByRole("textbox", { name: "Name" });
    expect(name).toHaveValue("R1.2027");
    await user.clear(name);
    await user.type(name, "R9.2027");
    await user.click(within(dialog).getByRole("button", { name: "Rename launch" }));

    expect(await screen.findByRole("heading", { level: 1, name: "R9.2027" })).toBeInTheDocument();
    expect(calls).toContainEqual({
      method: "PATCH",
      path: `/api/launches/${launchFixture.id}`,
      body: { name: "R9.2027" },
    });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("archives only after the confirmation, then goes Home", async () => {
    const { user, calls, router } = openLaunch();

    await user.click(await screen.findByRole("button", { name: "Archive launch" }));
    const dialog = await screen.findByRole("dialog", { name: "Archive launch?" });
    expect(dialog).toHaveTextContent("R1.2027 leaves the dashboard.");
    expect(calls).toHaveLength(0);
    await user.click(within(dialog).getByRole("button", { name: "Archive launch" }));

    await waitFor(() => expect(router.state.location.pathname).toBe("/"));
    expect(calls).toContainEqual({
      method: "POST",
      path: `/api/launches/${launchFixture.id}/archive`,
      body: undefined,
    });
    // The archived launch has left the dashboard's list.
    expect(await screen.findByRole("list", { name: "Launches" })).not.toHaveTextContent("R1.2027");
  });
});
