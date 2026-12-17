import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";
import type { Board } from "@/api/types";
import { boardCell, launchBoard, launchFixture, priyaMe, withCells } from "@/test/fixtures";
import { catalogHandlers, launchHandlers, launchWorld, sessionHandlers } from "@/test/handlers";
import { renderApp } from "@/test/renderApp";
import { server } from "@/test/server";

// The board is read every 20 ms instead of every 2 s while a cell is drafting.
vi.mock("@/lib/polling", () => ({ JOBS_POLL_MS: 20 }));

const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));
const [ALPHA_ONE] = launchBoard.rows.map((row) => row.solution_id) as [string];

/** The launch fixture's board with every cell that was to draft now drafting (three cells drafting). */
const queued: Board = withCells(
  launchBoard,
  launchBoard.cells.map((cell) =>
    cell.status === "to_draft" ? boardCell(cell.solution_id, cell.asset_key, "drafting") : cell,
  ),
);
/** Alpha one's drafts have finished; Beta three's is still drafting. */
const partly: Board = withCells(
  queued,
  queued.cells.map((cell) =>
    cell.solution_id === ALPHA_ONE && cell.status === "drafting"
      ? boardCell(cell.solution_id, cell.asset_key, "ready_for_review")
      : cell,
  ),
);
/** Nothing is drafting any more. */
const finished: Board = withCells(
  partly,
  partly.cells.map((cell) =>
    cell.status === "drafting"
      ? boardCell(cell.solution_id, cell.asset_key, "ready_for_review")
      : cell,
  ),
);

describe("BoardTab: polling", () => {
  it("reads the board while a cell is drafting, shows each step, then stops", async () => {
    const frames = [queued, partly, finished];
    let frame = 0;
    let reads = 0;
    server.use(
      http.get(`*/api/launches/${launchFixture.id}/board`, () => {
        reads += 1;
        return HttpResponse.json(frames[frame]);
      }),
      ...sessionHandlers({ me: priyaMe }),
      ...catalogHandlers(),
      ...launchHandlers(launchWorld()),
    );
    const { queryClient } = renderApp(`/launches/${launchFixture.id}?tab=board`);
    // The dashboard's list, as if the person had just come from Home: it goes stale when drafting ends.
    await queryClient.fetchQuery({ queryKey: ["launches"], queryFn: () => [] });

    expect(await screen.findByText("Drafting 3 assets. This page updates itself.")).toBeVisible();
    const table = await screen.findByRole("table", { name: "Launch board" });
    expect(within(table).getAllByRole("link", { name: /\. Drafting\./ })).toHaveLength(3);
    expect(queryClient.getQueryState(["launches"])?.isInvalidated).toBe(false);

    frame = 1;
    expect(await screen.findByText("Drafting 1 asset. This page updates itself.")).toBeVisible();
    expect(within(table).getAllByRole("link", { name: /\. Drafting\./ })).toHaveLength(1);

    frame = 2;
    await waitFor(() =>
      expect(screen.queryByText(/Drafting \d+ assets?\./)).not.toBeInTheDocument(),
    );
    expect(within(table).queryByRole("link", { name: /\. Drafting\./ })).not.toBeInTheDocument();
    // The last drafting cell finishing makes the dashboard's readiness stale.
    await waitFor(() => expect(queryClient.getQueryState(["launches"])?.isInvalidated).toBe(true));

    // Nothing is drafting, so the polling has stopped.
    await pause(100);
    const settled = reads;
    await pause(150);
    expect(reads).toBe(settled);
  });
});
