import { setupServer } from "msw/node";
import {
  brandingHandler,
  emptyDashboardHandlers,
  healthHandler,
  llmStatusHandler,
} from "./handlers";

/**
 * The mock API. `setup.ts` starts it and resets it after every test; tests add handlers with `server.use`.
 * Its defaults are the empty theme (`GET /api/branding`) and a healthy `GET /api/health`, which every page
 * asks for, the mock worker's status (`GET /api/llm/status`, which the shell's status line reads), and the empty
 * launch and solution lists that Home reads. `resetHandlers` goes back to them, and a
 * test overrides one with `server.use(...)`, for example `brandingHandler(brandedTheme)`.
 */
export const server = setupServer(
  brandingHandler(),
  healthHandler,
  llmStatusHandler(),
  ...emptyDashboardHandlers,
);
