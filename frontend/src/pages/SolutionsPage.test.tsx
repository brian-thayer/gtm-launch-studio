import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse, type HttpHandler } from "msw";
import { describe, expect, it } from "vitest";
import { adminMe, noTierSolution, solutionFixture, viewerMe } from "@/test/fixtures";
import {
  catalogHandlers,
  sessionHandlers,
  solutionHandlers,
  solutionWorld,
  type Call,
} from "@/test/handlers";
import { renderApp } from "@/test/renderApp";
import { server } from "@/test/server";

const empty = http.get("*/api/solutions", () => HttpResponse.json([]));

async function openSolutions(me = adminMe, ...overrides: HttpHandler[]) {
  const calls: Call[] = [];
  server.use(
    ...overrides,
    ...sessionHandlers({ me }),
    ...catalogHandlers(),
    ...solutionHandlers(solutionWorld(), calls),
  );
  const rendered = renderApp("/solutions");
  await screen.findByRole("heading", { level: 1, name: "Solutions" }, { timeout: 5000 });
  return { ...rendered, calls };
}

describe("SolutionsPage", () => {
  it("lists each solution with its tier label and last updated time", async () => {
    await openSolutions(
      adminMe,
      http.get("*/api/solutions", () =>
        HttpResponse.json([solutionFixture, { ...noTierSolution, id: "other", name: "Gadget" }]),
      ),
    );

    const table = await screen.findByRole("table", { name: "Solutions" });
    const [, widget, gadget] = within(table).getAllByRole("row");
    expect(within(widget!).getByRole("link", { name: "Widget launch" })).toHaveAttribute(
      "href",
      `/solutions/${solutionFixture.id}`,
    );
    // The tier is shown by its catalog label, and an empty value is "(None)".
    expect(within(widget!).getByText("Big")).toBeInTheDocument();
    expect(within(gadget!).getByText("(None)")).toBeInTheDocument();
    expect(within(table).getByRole("columnheader", { name: "Last updated" })).toBeInTheDocument();
  });

  it("shows an empty state with a Create solution action", async () => {
    await openSolutions(adminMe, empty);

    expect(await screen.findByRole("heading", { name: "No solutions yet" })).toBeInTheDocument();
    expect(
      screen.getByText("Create a solution or import one from an Aha! export to start."),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Create solution" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Import from Aha!" })).toBeEnabled();
  });

  it("creates a solution from the dialog and opens it", async () => {
    const { user, router, calls } = await openSolutions(adminMe, empty);
    await user.click(await screen.findByRole("button", { name: "Create solution" }));

    // Focus moves into the dialog, onto the first field.
    const dialog = await screen.findByRole("dialog", { name: "Create solution" });
    const name = within(dialog).getByRole("textbox", { name: "Name" });
    await waitFor(() => expect(name).toHaveFocus());

    await user.type(name, "  Gadget launch ");
    await user.click(within(dialog).getByRole("button", { name: "Create solution" }));

    await waitFor(() => expect(router.state.location.pathname).toBe("/solutions/new-solution"));
    expect(calls).toContainEqual({
      method: "POST",
      path: "/api/solutions",
      body: { name: "Gadget launch" },
    });
  });

  it("asks for a name before it creates anything, and Cancel closes the dialog", async () => {
    const { user, calls } = await openSolutions(adminMe, empty);
    const trigger = await screen.findByRole("button", { name: "Create solution" });
    await user.click(trigger);
    const dialog = await screen.findByRole("dialog", { name: "Create solution" });

    await user.click(within(dialog).getByRole("button", { name: "Create solution" }));
    expect(await within(dialog).findByText("Name is required")).toBeInTheDocument();
    expect(calls).toHaveLength(0);

    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await waitFor(() => expect(trigger).toHaveFocus());
  });

  it("shows a plain error in the dialog when the server fails", async () => {
    const { user } = await openSolutions(
      adminMe,
      empty,
      http.post("*/api/solutions", () => HttpResponse.json({ detail: "boom" }, { status: 500 })),
    );
    await user.click(await screen.findByRole("button", { name: "Create solution" }));
    const dialog = await screen.findByRole("dialog");
    await user.type(within(dialog).getByRole("textbox", { name: "Name" }), "Gadget");
    await user.click(within(dialog).getByRole("button", { name: "Create solution" }));

    // A server error gets no reason: what it says is for the logs, not for the screen.
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "Could not create solution. Try again.",
    );
  });

  it("disables Create solution for a reader and says why", async () => {
    await openSolutions(viewerMe);

    expect(await screen.findByRole("button", { name: "Create solution" })).toBeDisabled();
    expect(
      screen.getByText(/You can read solutions but not create or import them/),
    ).toBeInTheDocument();
    // Everything stays readable.
    expect(screen.getByRole("link", { name: "Widget launch" })).toBeInTheDocument();
  });

  it("shows the forbidden page when the server refuses the list", async () => {
    server.use(
      ...sessionHandlers({ me: adminMe }),
      ...catalogHandlers(),
      http.get("*/api/solutions", () =>
        HttpResponse.json({ detail: "forbidden" }, { status: 403 }),
      ),
    );
    renderApp("/solutions");

    expect(
      await screen.findByRole("heading", { level: 1, name: "You don't have access to solutions" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("table", { name: "Solutions" })).not.toBeInTheDocument();
  });

  it("tells a reader who to contact when there are no solutions", async () => {
    await openSolutions(viewerMe, empty);

    expect(await screen.findByRole("heading", { name: "No solutions yet" })).toBeInTheDocument();
    expect(screen.getByText(/Contact your administrator/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Create solution" })).not.toBeInTheDocument();
  });
});
