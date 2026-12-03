import { screen, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { adminMe, brandedTheme, viewerMe } from "@/test/fixtures";
import { brandingHandler, sessionHandlers } from "@/test/handlers";
import { renderApp } from "@/test/renderApp";
import { server } from "@/test/server";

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

  it("makes Solutions the main action, in the sidebar and on the page", async () => {
    server.use(...sessionHandlers({ me: viewerMe }));
    renderApp("/");

    const open = await screen.findByRole("link", { name: "Open solutions" });
    expect(open).toHaveAttribute("href", "/solutions");
    // The card comes first, ahead of the catalog's.
    expect(
      open.compareDocumentPosition(screen.getByRole("link", { name: "Open the catalog" })),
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
});
