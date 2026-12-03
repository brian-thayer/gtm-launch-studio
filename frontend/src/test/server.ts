import { setupServer } from "msw/node";
import { brandingHandler, healthHandler } from "./handlers";

/**
 * The mock API. `setup.ts` starts it and resets it after every test; tests add handlers with `server.use`.
 * Its defaults are the empty theme (`GET /api/branding`) and a healthy `GET /api/health`, which every page
 * asks for. `resetHandlers` goes back to them, and a test overrides one with `server.use(...)`, for
 * example `brandingHandler(brandedTheme)`.
 */
export const server = setupServer(brandingHandler(), healthHandler);
