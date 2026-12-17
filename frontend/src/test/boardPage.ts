import { screen, within } from "@testing-library/react";
import type { HttpHandler } from "msw";
import type { Me } from "@/api/types";
import { launchBoard, launchFixture, priyaMe } from "@/test/fixtures";
import {
  catalogHandlers,
  launchHandlers,
  launchWorld,
  sessionHandlers,
  type Call,
  type LaunchWorld,
} from "@/test/handlers";
import { renderApp } from "@/test/renderApp";
import { server } from "@/test/server";

/** What the launch board's tests share: opening the Board tab as a person and reading the grid. */

export const BOARD_PATH = `/launches/${launchFixture.id}?tab=board`;
export const GENERATE_PATH = `/api/launches/${launchFixture.id}/generate`;
export const [ALPHA_ONE, ALPHA_TWO, BETA_THREE] = launchBoard.rows.map(
  (row) => row.solution_id,
) as [string, string, string];

/** The board tab as `me`. `overrides` go first: MSW answers with the first handler that matches. */
export function openBoard({
  me = priyaMe,
  world = launchWorld(),
  overrides = [],
  extra = [],
  path = BOARD_PATH,
}: {
  me?: Me;
  world?: LaunchWorld;
  overrides?: HttpHandler[];
  extra?: HttpHandler[];
  path?: string;
} = {}) {
  const calls: Call[] = [];
  server.use(
    ...overrides,
    ...sessionHandlers({ me }),
    ...catalogHandlers(),
    ...launchHandlers(world, calls),
    ...extra,
  );
  return { ...renderApp(path), calls, world };
}

export const generateCalls = (calls: Call[]) => calls.filter((call) => call.path === GENERATE_PATH);

export const board = () => screen.findByRole("table", { name: "Launch board" });

export const rowOf = (table: HTMLElement, name: string) =>
  within(table).getByRole("row", { name: new RegExp(name) });

/**
 * The solutions the grid shows, by their row headers. The tier headings are row-group headers
 * (`scope="rowgroup"`), so they are not solutions.
 */
export const shownRows = (table: HTMLElement): string[] =>
  Array.from(table.querySelectorAll('th[scope="row"]')).map((header) => header.textContent ?? "");

/**
 * The status each cell of a solution's row draws, left to right, from the chip's `data-status` ("none" for a
 * dash: the solution's plan has no such asset). The checkbox cell and the folded column's spacer are left out.
 */
export const statusesOf = (row: HTMLElement): string[] =>
  Array.from(row.querySelectorAll("td"))
    .filter((cell) => !cell.hasAttribute("aria-hidden"))
    .slice(1)
    .map((cell) => cell.querySelector("[data-status]")?.getAttribute("data-status") ?? "none");
