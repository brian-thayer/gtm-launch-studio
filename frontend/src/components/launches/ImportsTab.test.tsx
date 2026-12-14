import { screen, within } from "@testing-library/react";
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
