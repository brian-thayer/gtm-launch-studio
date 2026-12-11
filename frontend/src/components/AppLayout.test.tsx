import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { adminMe, brandedTheme, launchFixture, priyaMe, viewerMe } from "@/test/fixtures";
import {
  brandingHandler,
  catalogHandlers,
  launchHandlers,
  launchWorld,
  sessionHandlers,
} from "@/test/handlers";
import { renderApp } from "@/test/renderApp";
import { server } from "@/test/server";

describe("AppLayout theme (ADR-0008)", () => {
  it("shows the catalog's logo, decorative, beside the product name", async () => {
    server.use(brandingHandler(brandedTheme), ...sessionHandlers({ me: viewerMe }));
    renderApp("/");

    const home = await screen.findByRole("link", { name: "GTM Launch Studio home" });
    const logo = await within(home).findByTestId("brand-logo");
    expect(logo).toHaveAttribute("src", brandedTheme.logo_url);
    expect(logo).toHaveAttribute("alt", "");
  });

  it("has no logo and no broken image when the catalog has none", async () => {
    server.use(...sessionHandlers({ me: viewerMe }));
    renderApp("/");

    const home = await screen.findByRole("link", { name: "GTM Launch Studio home" });
    expect(within(home).queryByTestId("brand-logo")).not.toBeInTheDocument();
    expect(home).toHaveTextContent("GTM Launch Studio");
  });

  it("applies the catalog's colours to the document, on the login page too", async () => {
    server.use(brandingHandler(brandedTheme), ...sessionHandlers({ me: null }));
    renderApp("/login");

    await screen.findByRole("button", { name: "Log in as Avery Admin" });
    await expect
      .poll(() => document.documentElement.style.getPropertyValue("--primary"))
      .toBe(brandedTheme.colors.primary);
  });
});

describe("AppLayout", () => {
  it("hides the Activity nav item from a viewer, who lacks audit:read", async () => {
    server.use(...sessionHandlers({ me: viewerMe }));
    renderApp("/");

    const nav = await screen.findByRole("navigation", { name: "Main" });
    expect(within(nav).getByRole("link", { name: "Home" })).toBeInTheDocument();
    expect(within(nav).queryByRole("link", { name: "Activity" })).not.toBeInTheDocument();
  });

  it("shows Activity to a user with audit:read", async () => {
    server.use(...sessionHandlers({ me: adminMe }));
    renderApp("/");

    const nav = await screen.findByRole("navigation", { name: "Main" });
    expect(within(nav).getByRole("link", { name: "Activity" })).toBeInTheDocument();
  });

  it("links to Catalog for a user with catalog:read", async () => {
    server.use(...sessionHandlers({ me: viewerMe }), ...catalogHandlers());
    const { user, router } = renderApp("/");

    const nav = await screen.findByRole("navigation", { name: "Main" });
    await user.click(within(nav).getByRole("link", { name: "Catalog" }));

    expect(router.state.location.pathname).toBe("/catalog");
    expect(await screen.findByRole("heading", { level: 1, name: "Catalog" })).toBeInTheDocument();
  });

  it("hides Catalog from a user without catalog:read", async () => {
    const noCatalogMe = { ...viewerMe, permissions: ["solution:read" as const] };
    server.use(...sessionHandlers({ me: noCatalogMe }));
    renderApp("/");

    const nav = await screen.findByRole("navigation", { name: "Main" });
    expect(within(nav).queryByText("Catalog")).not.toBeInTheDocument();
  });

  it("marks Home as the current item on a launch's page, and on no other", async () => {
    server.use(
      ...sessionHandlers({ me: priyaMe }),
      ...catalogHandlers(),
      ...launchHandlers(launchWorld()),
    );
    const { user, router } = renderApp(`/launches/${launchFixture.id}`);

    const nav = await screen.findByRole("navigation", { name: "Main" });
    expect(within(nav).getByRole("link", { name: "Home" })).toHaveAttribute("aria-current", "true");
    expect(within(nav).getByRole("link", { name: "Solutions" })).not.toHaveAttribute(
      "aria-current",
    );

    await user.click(within(nav).getByRole("link", { name: "Solutions" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/solutions"));
    expect(within(nav).getByRole("link", { name: "Home" })).not.toHaveAttribute("aria-current");
    expect(within(nav).getByRole("link", { name: "Solutions" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("shows who is signed in and their roles in the top bar", async () => {
    server.use(...sessionHandlers({ me: viewerMe }));
    renderApp("/");

    const banner = await screen.findByRole("banner");
    expect(within(banner).getByRole("button", { name: viewerMe.display_name })).toBeInTheDocument();
    const roles = within(banner).getByRole("group", { name: "Your roles" });
    // The label comes from the server (`me.role_info`), not from the role key.
    expect(within(roles).getByText("Viewer")).toBeInTheDocument();
  });

  it("stays signed in and says so when signing out fails", async () => {
    server.use(
      http.post("*/api/auth/logout", () => HttpResponse.json({ detail: "boom" }, { status: 500 })),
      ...sessionHandlers({ me: adminMe }),
    );
    const { user, router } = renderApp("/");

    await user.click(await screen.findByRole("button", { name: adminMe.display_name }));
    await user.click(await screen.findByRole("menuitem", { name: "Log out" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Could not log out");
    expect(router.state.location.pathname).toBe("/");
  });

  it("signs out from the user menu and returns to the login page", async () => {
    server.use(...sessionHandlers({ me: adminMe }));
    const { user, router } = renderApp("/");

    await user.click(await screen.findByRole("button", { name: adminMe.display_name }));
    await user.click(await screen.findByRole("menuitem", { name: "Log out" }));

    expect(
      await screen.findByRole("button", { name: "Log in as Avery Admin" }),
    ).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/login");
  });
});
