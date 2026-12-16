import { render, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";
import type { AssetSummary } from "@/api/types";
import { VersionCompare } from "@/components/drafts/VersionCompare";
import { catalogWithDecider, draftDetail, draftSummary, priyaMe } from "@/test/fixtures";
import {
  catalogHandlers,
  sessionHandlers,
  solutionHandlers,
  solutionWorld,
  type SolutionWorld,
} from "@/test/handlers";
import { renderApp } from "@/test/renderApp";
import { server } from "@/test/server";

vi.mock("@/lib/polling", () => ({ JOBS_POLL_MS: 20 }));

const OLD = "# Brief\n\nWidget sends reports.\nIt runs weekly.";
const NEW = "# Brief\n\nWidget sends reports by email.\nIt runs weekly.\nIt needs no setup.";

describe("VersionCompare", () => {
  it("marks every added and removed line with a character and a spoken word, not colour alone", () => {
    render(<VersionCompare fromLabel="version 1" toLabel="version 2" before={OLD} after={NEW} />);

    expect(
      screen.getByText(
        "From version 1 to version 2: 2 lines added, 1 line removed. Lines marked + are new, and lines marked - were removed.",
      ),
    ).toBeInTheDocument();
    const region = screen.getByRole("region", { name: "Changes from version 1 to version 2" });
    // A scrolling region is reachable by keyboard.
    expect(region).toHaveAttribute("tabindex", "0");
    const rows = within(region).getAllByRole("listitem");
    expect(rows.map((row) => row.textContent)).toEqual([
      " # Brief",
      // A blank line holds a non-breaking space, so its row doesn't collapse.
      " \u00a0",
      "-Removed: Widget sends reports.",
      "+Added: Widget sends reports by email.",
      " It runs weekly.",
      "+Added: It needs no setup.",
    ]);
    // The symbol is for sight, and the word for a screen reader.
    const removed = rows[2]!;
    expect(removed.querySelector("[aria-hidden]")).toHaveTextContent("-");
    expect(within(removed).getByText("Removed:")).toHaveClass("sr-only");
    expect(within(rows[3]!).getByText("Added:")).toHaveClass("sr-only");
    expect(within(rows[0]!).queryByText(/Added:|Removed:/)).toBeNull();
  });

  it("says there are no differences, with the version names", () => {
    render(<VersionCompare fromLabel="version 1" toLabel="version 3" before={OLD} after={OLD} />);

    expect(screen.getByText("No differences between version 1 and version 3.")).toBeInTheDocument();
    expect(screen.queryByRole("region")).toBeNull();
  });

  it("counts a single line in the singular", () => {
    render(
      <VersionCompare
        fromLabel="version 1"
        toLabel="version 2"
        before={"a\nb"}
        after={"a\nb\nc"}
      />,
    );

    expect(screen.getByText(/1 line added, 0 lines removed/)).toBeInTheDocument();
  });

  it("points to the files when the texts differ in too many places to compare here", () => {
    const lines = (prefix: string) =>
      Array.from({ length: 2100 }, (_, index) => `${prefix}${index}`).join("\n");
    render(
      <VersionCompare
        fromLabel="version 1"
        toLabel="version 2"
        before={lines("a")}
        after={lines("b")}
      />,
    );

    expect(
      screen.getByText(
        "These versions differ in too many places to compare here. Download both and compare the files.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByRole("region")).toBeNull();
  });
});

// ---- Through the draft viewer ---------------------------------------------------------------------------------

/** The Brief at version 2 with version 1 behind it. `formats` is what the API says can be downloaded. */
function twoVersions(renderable = ["html", "md"]): SolutionWorld {
  const base = draftSummary("brief", "Brief", { renderable_formats: renderable });
  const older = {
    ...base.latest,
    id: "version-brief-1",
    version: 1,
    created_at: "2026-12-02T09:00:00Z",
  };
  const summary: AssetSummary = {
    ...base,
    version_count: 2,
    latest: { ...base.latest, id: "version-brief-2", version: 2 },
  };
  return solutionWorld({
    assets: [summary],
    details: { brief: draftDetail(summary, { rendered_md: NEW, older_versions: [older] }) },
  });
}

async function openDrafts(world: SolutionWorld) {
  server.use(
    ...sessionHandlers({ me: priyaMe }),
    http.get("*/api/catalog", () => HttpResponse.json(catalogWithDecider)),
    ...catalogHandlers(),
    ...solutionHandlers(world),
  );
  const rendered = renderApp(`/solutions/${world.solution.id}?tab=drafts`);
  await screen.findByRole("heading", { level: 1, name: world.solution.name }, { timeout: 5000 });
  return rendered;
}

describe("Compare versions in the draft viewer", () => {
  it("reads the earlier Markdown only once it is picked, then shows what the newest version changed", async () => {
    const asked: string[] = [];
    server.use(
      http.get("*/api/drafts/:versionId/render", ({ params, request }) => {
        asked.push(
          `${String(params.versionId)}?${new URL(request.url).searchParams.get("format")}`,
        );
        return new HttpResponse(OLD, { headers: { "content-type": "text/markdown" } });
      }),
    );
    const { user } = await openDrafts(twoVersions());

    const heading = await screen.findByRole("heading", { name: "Compare versions" });
    const section = heading.closest("section")!;
    // Nothing is fetched until a version is chosen.
    expect(asked).toEqual([]);
    const select = within(section).getByLabelText("Compare version 2 with");
    expect(within(select).getByRole("option", { name: /^Version 1, / })).toBeInTheDocument();

    await user.selectOptions(select, "version-brief-1");

    const region = await within(section).findByRole("region", {
      name: "Changes from version 1 to version 2",
    });
    expect(asked).toEqual(["version-brief-1?md"]);
    expect(within(region).getByText("Removed:").parentElement).toHaveTextContent(
      "Widget sends reports.",
    );
    expect(within(region).getByText("Widget sends reports by email.")).toBeInTheDocument();
    expect(within(region).getByText("It needs no setup.")).toBeInTheDocument();

    // Going back to "Choose an earlier version" clears the comparison.
    await user.selectOptions(select, "");
    await waitFor(() => expect(within(section).queryByRole("region")).toBeNull());
  });

  it("says it could not load the earlier version", async () => {
    server.use(
      http.get("*/api/drafts/:versionId/render", () =>
        HttpResponse.json({ detail: "boom" }, { status: 500 }),
      ),
    );
    const { user } = await openDrafts(twoVersions());

    const heading = await screen.findByRole("heading", { name: "Compare versions" });
    const section = heading.closest("section")!;
    await user.selectOptions(
      within(section).getByLabelText("Compare version 2 with"),
      "version-brief-1",
    );

    expect(await within(section).findByRole("alert")).toHaveTextContent(
      "Could not load version 1. Try again.",
    );
  });

  it("is not offered when the draft has no earlier version", async () => {
    const base = draftSummary("brief", "Brief");
    await openDrafts(solutionWorld({ assets: [base] }));

    await screen.findByRole("region", { name: "What changed since this draft" });
    expect(screen.queryByRole("heading", { name: "Compare versions" })).toBeNull();
  });

  it("is not offered for an asset that has no Markdown to compare", async () => {
    await openDrafts(twoVersions(["html"]));

    await screen.findByRole("region", { name: "What changed since this draft" });
    expect(screen.queryByRole("heading", { name: "Compare versions" })).toBeNull();
  });
});
