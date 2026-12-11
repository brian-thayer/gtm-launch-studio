import "@testing-library/jest-dom/vitest";
import { cleanup, configure } from "@testing-library/react";
import { afterAll, afterEach, beforeAll, vi } from "vitest";
import { applyTheme } from "@/theme/branding";
import { server } from "./server";

// Node can't build a Request from the relative URL the shared client uses, so every test gets a client
// with an absolute base URL. Its requests go through `fetch`, where MSW answers them (see `server.ts`).
// `fetch` is looked up per call: openapi-fetch would otherwise keep the one that existed when the client
// was built, which is before `server.listen()` replaces it.
// A test that wants a plain `fetch` mock builds its own client with `createApiClient({ fetch })` (see
// `src/api/client.test.ts`).
vi.mock("@/api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/client")>();
  return {
    ...actual,
    api: actual.createApiClient({
      baseUrl: "http://localhost",
      fetch: (request: Request) => globalThis.fetch(request),
    }),
  };
});

// The first test of a file renders the whole app cold, and with every test file running in parallel that can
// take longer than Testing Library's 1 s default for `findBy` and `waitFor`. A passing test is no slower for
// the higher limit; only a failing one waits.
configure({ asyncUtilTimeout: 5000 });

// The router restores scroll positions; jsdom doesn't implement scrolling and complains each time.
window.scrollTo = () => {};

// An endpoint with no handler fails the test loudly instead of reaching a real network.
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));

// Vitest globals are off, so Testing Library cannot register its own cleanup.
afterEach(() => {
  cleanup();
  server.resetHandlers();
  // A test that applied a catalog theme leaves CSS variables on <html>: start the next one neutral.
  applyTheme({});
});

afterAll(() => server.close());
