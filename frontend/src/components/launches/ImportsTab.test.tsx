import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse, type HttpHandler } from "msw";
import { describe, expect, it } from "vitest";
import { importRecord, launchFixture, launchSolution, priyaMe } from "@/test/fixtures";
import {
  catalogHandlers,
  importHandlers,
  importWorld,
  launchHandlers,
  launchWorld,
  sessionHandlers,
  type ImportWorld,
  type LaunchWorld,
} from "@/test/handlers";
import { renderApp } from "@/test/renderApp";
import { server } from "@/test/server";

const IMPORTS_PATH = `/launches/${launchFixture.id}?tab=imports`;

/** The page at `path` as Priya. `extra` handlers go first: MSW uses the first match. */
function openLaunch(
  path: string,
  {
    world = importWorld(),
    launches = launchWorld(),
    extra = [],
  }: {
    world?: ImportWorld;
    launches?: LaunchWorld;
    extra?: HttpHandler[];
  } = {},
) {
  server.use(
    ...extra,
    ...sessionHandlers({ me: priyaMe }),
    ...catalogHandlers(),
    ...launchHandlers(launches),
    ...importHandlers(world),
  );
  return renderApp(path);
}

describe("ImportsTab", () => {
  it("is a tab of the launch page, kept in the URL", async () => {
    const { user, router } = openLaunch(`/launches/${launchFixture.id}`);
    const tabs = await screen.findByRole("tablist");
    expect(
      within(tabs)
        .getAllByRole("tab")
        .map((tab) => tab.textContent),
    ).toEqual(["Board", "Solutions", "Imports", "Team", "Activity"]);
    await user.click(within(tabs).getByRole("tab", { name: "Imports" }));
    expect(router.state.location.search).toEqual({ tab: "imports" });
    expect(await screen.findByRole("table", { name: "Imports" })).toBeInTheDocument();
  });

  it("lists each import with when, who, the file and its counts for this launch", async () => {
    openLaunch(IMPORTS_PATH);
    const table = await screen.findByRole("table", { name: "Imports" });
    const [row] = within(table).getAllByRole("row").slice(1);

    expect(within(row!).getByText(/\d+ Dec 2026, \d\d:\d\d/)).toBeInTheDocument();
    expect(within(row!).getByText(importRecord.imported_by.display_name)).toBeInTheDocument();
    expect(within(row!).getByText("aha_launch_mix.xlsx")).toBeInTheDocument();
    expect(within(row!).getByText("Sheet: Report")).toBeInTheDocument();
    expect(
      within(row!).getByText(
        "1 created, 1 updated, 0 unchanged. 1 fact added, 1 changed, 1 retired",
      ),
    ).toBeInTheDocument();
  });

  it("opens an import to its change report and closes it again", async () => {
    const { user } = openLaunch(IMPORTS_PATH);
    const open = await screen.findByRole("button", {
      name: /^Show changes for aha_launch_mix\.xlsx/,
    });
    expect(open).toHaveAttribute("aria-expanded", "false");
    await user.click(open);

    const report = await screen.findByRole("list", { name: "Solutions in this import" });
    expect(screen.getByRole("button", { name: /^Hide changes for/ })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    const created = within(report).getByText("Guided setup").closest("details")!;
    expect(created).toHaveTextContent("Created");
    await user.click(within(created).getByText("Guided setup"));
    const facts = within(created).getByRole("list", { name: "Fact changes" });
    expect(within(facts).getByText("Added")).toBeInTheDocument();
    expect(within(facts).getByText("A step-by-step checklist.")).toBeInTheDocument();

    const updated = within(report).getByText("Scheduled report email").closest("details")!;
    await user.click(within(updated).getByText("Scheduled report email"));
    expect(within(updated).getByText("38% of the text changed")).toBeInTheDocument();
    expect(within(updated).getByText("Old value")).toBeInTheDocument();
    expect(within(updated).getByText("New value")).toBeInTheDocument();
    expect(within(updated).getByText("Last value")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /^Hide changes for/ }));
    expect(screen.queryByRole("list", { name: "Solutions in this import" })).toBeNull();
  });

  it("says so when the launch has no imports yet", async () => {
    openLaunch(IMPORTS_PATH, { world: importWorld({ imports: [] }) });
    expect(await screen.findByRole("heading", { name: "No imports yet" })).toBeInTheDocument();
    expect(screen.getByText(/appear here, with the facts each one changed/)).toBeInTheDocument();
  });

  it("shows the API's reason when the history can't be read", async () => {
    openLaunch(IMPORTS_PATH, {
      extra: [
        http.get("*/api/launches/:id/imports", () =>
          HttpResponse.json({ detail: "no such launch" }, { status: 404 }),
        ),
      ],
    });
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not load imports. No such launch.",
    );
  });

  it("says when a report can't be read", async () => {
    const { user } = openLaunch(IMPORTS_PATH, {
      extra: [
        http.get("*/api/launches/:id/imports/:importId/changes", () =>
          HttpResponse.json({ detail: "boom" }, { status: 500 }),
        ),
      ],
    });
    await user.click(await screen.findByRole("button", { name: /^Show changes for/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not load changes. Try again.",
    );
  });

  it("shows a solution's Aha! reference in the Solutions tab", async () => {
    const world = launchWorld({
      solutions: [
        { ...launchSolution, aha_reference: "SOL-77" },
        { ...launchSolution, id: "plain", name: "By hand", aha_reference: null },
      ],
    });
    openLaunch(`/launches/${launchFixture.id}?tab=solutions`, { launches: world });
    const table = await screen.findByRole("table", { name: "Solutions in this launch" });
    expect(within(table).getByRole("row", { name: /Widget launch/ })).toHaveTextContent("SOL-77");
    expect(within(table).getByRole("row", { name: /By hand/ })).toHaveTextContent("(None)");
  });
});

describe("ImportsTab: impact on drafts", () => {
  /** An import's report with the solution that was updated opened: "Scheduled report email" (sol-2). */
  async function openUpdated(options: Parameters<typeof openLaunch>[1] = {}) {
    const rendered = openLaunch(IMPORTS_PATH, options);
    await rendered.user.click(await screen.findByRole("button", { name: /^Show changes for/ }));
    const report = await screen.findByRole("list", { name: "Solutions in this import" });
    const updated = within(report).getByText("Scheduled report email").closest("details")!;
    await rendered.user.click(within(updated).getByText("Scheduled report email"));
    return { ...rendered, report, updated };
  }

  it("lists the drafts the import made stale, with severity, where review stands and what changed", async () => {
    const { updated } = await openUpdated();

    // The count is in the solution's line, so it can be read without opening it.
    await waitFor(() => expect(updated).toHaveTextContent("2 drafts to update"));
    const list = await within(updated).findByRole("list", { name: "Drafts that need an update" });
    const [brief, deepDive] = within(list).getAllByRole("listitem") as [HTMLElement, HTMLElement];

    // Each draft is a link to it, by the catalog's name.
    expect(within(brief).getByRole("link", { name: "Brief" })).toHaveAttribute(
      "href",
      "/solutions/sol-2?tab=drafts&asset=brief",
    );
    expect(brief).toHaveTextContent("Major");
    expect(brief).toHaveTextContent("Approved");
    expect(brief).not.toHaveTextContent("Deferred");
    // The facts are named the way the change report names them.
    expect(brief).toHaveTextContent("Facts this import changed: Comments");

    expect(within(deepDive).getByRole("link", { name: "Deep dive" })).toHaveAttribute(
      "href",
      "/solutions/sol-2?tab=drafts&asset=deep_dive",
    );
    expect(deepDive).toHaveTextContent("Minor");
    expect(deepDive).toHaveTextContent("Ready for review");
    expect(deepDive).toHaveTextContent("Deferred");
    expect(deepDive).toHaveTextContent("Facts this import changed: Description");
  });

  it("has no impact section for a solution the import created: it had no drafts", async () => {
    const { report } = await openUpdated();

    const created = within(report).getByText("Guided setup").closest("details")!;
    expect(created).not.toHaveTextContent("Impact on drafts");
    expect(created).not.toHaveTextContent("to update");
  });

  it("says when the import made no draft stale", async () => {
    const { updated } = await openUpdated({ world: importWorld({ impact: [] }) });

    expect(
      await within(updated).findByText("No draft needs an update because of this import."),
    ).toBeInTheDocument();
    expect(updated).not.toHaveTextContent("to update");
    expect(within(updated).queryByRole("list", { name: "Drafts that need an update" })).toBeNull();
  });

  it("says when the impact can't be read, and still shows the fact changes", async () => {
    const { updated } = await openUpdated({
      extra: [
        http.get("*/api/launches/:id/imports/:importId/impact", () =>
          HttpResponse.json({ detail: "boom" }, { status: 500 }),
        ),
      ],
    });

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not load which drafts need an update. Try again.",
    );
    expect(within(updated).getByText("38% of the text changed")).toBeInTheDocument();
    expect(
      within(updated).queryByText("No draft needs an update because of this import."),
    ).toBeNull();
  });
});
