import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { delay, http, HttpResponse, type HttpHandler } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  adminMe,
  ahaImported,
  ahaPreview,
  meWith,
  missingColumnsBody,
  solutionFacts,
  solutionFixture,
  viewerMe,
} from "@/test/fixtures";
import {
  ahaHandlers,
  catalogHandlers,
  sessionHandlers,
  solutionHandlers,
  solutionWorld,
  type Call,
} from "@/test/handlers";
import { nodeFile, useNodeFormData } from "@/test/multipart";
import { renderApp } from "@/test/renderApp";
import { server } from "@/test/server";

// Uploads need Node's own FormData and File (see `multipart.ts`).
beforeEach(useNodeFormData);
afterEach(() => vi.unstubAllGlobals());

const exportFile = () => nodeFile("export.csv", "Name\nWidget", "text/csv");
const solutionPath = `/solutions/${solutionFixture.id}`;
const callsTo = (calls: Call[], path: string) => calls.filter((call) => call.path === path);
const noRowsPreview = http.post("*/api/aha/preview", () =>
  HttpResponse.json({ ...ahaPreview(), selected: null }),
);

/** Open the page as `me` and wait for the Import from Aha! button. `overrides` go first: MSW uses the first match. */
async function openImport({
  me = adminMe,
  path = "/solutions",
  overrides = [],
}: { me?: typeof adminMe; path?: string; overrides?: HttpHandler[] } = {}) {
  const calls: Call[] = [];
  server.use(
    ...overrides,
    ...sessionHandlers({ me }),
    ...catalogHandlers(),
    ...solutionHandlers(solutionWorld(), calls),
    ...ahaHandlers(calls),
  );
  const rendered = renderApp(path);
  const trigger = await screen.findByRole(
    "button",
    { name: "Import from Aha!" },
    { timeout: 5000 },
  );
  return { ...rendered, calls, trigger };
}

/** Open the dialog and upload a file, so the review step is showing. */
async function review(options: Parameters<typeof openImport>[0] = {}) {
  const opened = await openImport(options);
  await opened.user.click(opened.trigger);
  const start = await screen.findByRole("dialog", { name: "Import from Aha!" });
  await opened.user.upload(within(start).getByLabelText(/Drag and drop or select/), exportFile());
  const dialog = await screen.findByRole("dialog", { name: "Review the row" });
  const switchFor = (header: string) =>
    within(dialog).getByRole("switch", { name: `Include column ${header}` });
  const importButton = () => within(dialog).getByRole("button", { name: "Import row" });
  const imported = () => within(dialog).findByRole("heading", { name: "Row imported" });
  return { ...opened, dialog, switchFor, importButton, imported };
}

describe("AhaImportDialog", () => {
  it("shows how each column is read: a role as text and an icon, a sample and a switch", async () => {
    const { dialog } = await review();

    const table = within(dialog).getByRole("table", { name: "Columns in this row" });
    expect(within(table).getByRole("columnheader", { name: "Include column" })).toBeVisible();
    const [name, description, comments, owner] = within(table).getAllByRole("row").slice(1);

    expect(within(name!).getByText("Recognised")).toBeInTheDocument();
    expect(within(name!).getByText("summary")).toBeInTheDocument(); // the catalog key it was tagged with
    expect(within(name!).getByText("Widget")).toBeInTheDocument();
    expect(within(name!).getByRole("switch")).toBeChecked();
    expect(within(description!).getByText("Passed through")).toBeInTheDocument();
    expect(within(description!).getByRole("switch")).toBeChecked();
    // An ignored column starts off.
    expect(within(comments!).getByText("Ignored")).toBeInTheDocument();
    expect(within(comments!).getByRole("switch")).not.toBeChecked();
    // A column with no value has nothing to include.
    expect(within(owner!).getByText("(None)")).toBeInTheDocument();
    expect(within(owner!).getByRole("switch")).toBeDisabled();
  });

  it("sends the switches as include_ignored and exclude, and never touches the tier or generation", async () => {
    const { dialog, user, calls, switchFor, importButton, imported } = await review();

    await user.click(switchFor("Comments"));
    await user.click(switchFor("Description"));
    expect(switchFor("Comments")).toBeChecked();
    expect(switchFor("Description")).not.toBeChecked();
    await user.click(importButton());
    await imported();

    expect(callsTo(calls, "/api/aha/import")).toEqual([
      {
        method: "POST",
        path: "/api/aha/import",
        body: {
          blob_key: "blob-1",
          sheet: "Features",
          row_index: 0,
          solution_id: null,
          include_ignored: ["Comments"],
          exclude: ["Description"],
        },
      },
    ]);
    // The only requests that wrote anything are the preview and the import.
    expect(calls.map((call) => call.path)).toEqual(["/api/aha/preview", "/api/aha/import"]);
    expect(within(dialog).queryByText(/approve/i)).not.toBeInTheDocument();
  });

  it("will not import a row with every column switched off", async () => {
    const { user, switchFor, importButton } = await review();

    await user.click(switchFor("Name"));
    expect(importButton()).toBeEnabled();
    await user.click(switchFor("Description"));
    expect(importButton()).toBeDisabled();
  });

  it("shows the file's tier as a chip only, and reads again for another row or sheet", async () => {
    const { dialog, user, calls, switchFor } = await review();
    const previews = () => callsTo(calls, "/api/aha/preview").map((call) => call.body);

    expect(within(dialog).getByText("File says Big")).toBeInTheDocument();
    expect(previews()).toEqual([{ sheet: null, row: null }]);

    // Switching a column, then the row: a new preview, with the switches back at their defaults.
    await user.click(switchFor("Comments"));
    const rowSelect = within(dialog).getByRole("combobox", { name: "Select a row" });
    expect(within(rowSelect).getByRole("option", { name: "Widget (row 1)" })).toBeInTheDocument();
    await user.selectOptions(rowSelect, "1");
    await waitFor(() => expect(within(dialog).getByText("Gadget")).toBeInTheDocument());
    expect(previews().at(-1)).toEqual({ sheet: "Features", row: "1" });
    expect(within(dialog).queryByText(/File says/)).not.toBeInTheDocument();
    expect(switchFor("Comments")).not.toBeChecked();

    await user.click(within(dialog).getByRole("tab", { name: "Epics" }));
    await waitFor(() => expect(within(dialog).getByText("Big epic")).toBeInTheDocument());
    expect(previews().at(-1)).toEqual({ sheet: "Epics", row: "0" });
    expect(within(dialog).getByRole("combobox", { name: "Select a row" })).toHaveDisplayValue(
      "Big epic (row 1)",
    );
  });

  it("creates a new solution by default and says so in the summary", async () => {
    const { dialog, user, importButton, imported } = await review({
      overrides: [
        http.post("*/api/aha/import", () =>
          HttpResponse.json({ ...ahaImported, created_solution: true, solution_id: "new-one" }),
        ),
      ],
    });

    expect(within(dialog).getByRole("radio", { name: "Create solution" })).toBeChecked();
    expect(within(dialog).queryByRole("combobox", { name: "Select a solution" })).toBeNull();
    await user.click(importButton());
    await imported();

    expect(within(dialog).getByText("Solution created")).toBeInTheDocument();
    expect(within(dialog).getByRole("link", { name: "Open solution" })).toHaveAttribute(
      "href",
      "/solutions/new-one",
    );
  });

  it("adds to the chosen solution, and only once one is chosen", async () => {
    const { dialog, user, calls, importButton, imported } = await review();

    await user.click(within(dialog).getByRole("radio", { name: "Add to existing solution" }));
    expect(importButton()).toBeDisabled();
    await user.selectOptions(
      within(dialog).getByRole("combobox", { name: "Select a solution" }),
      "Widget launch",
    );
    await user.click(importButton());
    await imported();

    expect(callsTo(calls, "/api/aha/import")[0]!.body).toMatchObject({
      solution_id: solutionFixture.id,
    });
  });

  it("starts on the open solution when opened from one, and reads its facts again", async () => {
    let factReads = 0;
    const { dialog, user, calls, importButton, imported } = await review({
      path: solutionPath,
      overrides: [
        http.get("*/api/solutions/:id/facts", () => {
          factReads += 1;
          return HttpResponse.json(solutionFacts);
        }),
      ],
    });

    expect(within(dialog).getByRole("radio", { name: "Add to existing solution" })).toBeChecked();
    expect(within(dialog).getByRole("combobox", { name: "Select a solution" })).toHaveValue(
      solutionFixture.id,
    );
    const before = factReads;
    await user.click(importButton());
    await imported();

    expect(callsTo(calls, "/api/aha/import")[0]!.body).toMatchObject({
      solution_id: solutionFixture.id,
    });
    await waitFor(() => expect(factReads).toBeGreaterThan(before));
  });

  it("gives each step a heading, counts what changed, and opens the solution", async () => {
    const { dialog, user, router, importButton, imported } = await review();

    expect(within(dialog).getByRole("heading", { name: "Review the row" })).toBeInTheDocument();
    await user.click(importButton());
    expect(await imported()).toBeInTheDocument();
    expect(within(dialog).getByRole("status")).toHaveTextContent(
      "Imported row 'Widget': 2 added, 1 changed, 1 unchanged",
    );

    const link = within(dialog).getByRole("link", { name: "Open solution" });
    expect(link).toHaveAttribute("href", solutionPath);
    await user.click(link);
    await waitFor(() => expect(router.state.location.pathname).toBe(solutionPath));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("keeps the summary open when the first solution replaces the empty state with the list", async () => {
    let created = false;
    const { dialog, user, importButton, imported } = await review({
      overrides: [
        http.get("*/api/solutions", () => HttpResponse.json(created ? [solutionFixture] : [])),
        http.post("*/api/aha/import", () => {
          created = true;
          return HttpResponse.json({ ...ahaImported, created_solution: true });
        }),
      ],
    });
    // The button the dialog was opened from is in the empty state, which the list is about to replace.
    expect(screen.getByText("No solutions yet")).toBeInTheDocument();

    await user.click(importButton());
    await imported();
    expect(
      await screen.findByRole("table", { name: "Solutions", hidden: true }),
    ).toBeInTheDocument();
    expect(within(dialog).getByRole("link", { name: "Open solution" })).toBeInTheDocument();

    // Closing returns focus to the Import from Aha! button that is there now.
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Import from Aha!" })).toHaveFocus(),
    );
  });

  it("says when the row has nothing new", async () => {
    const { dialog, user, importButton, imported } = await review({
      overrides: [
        http.post("*/api/aha/import", () =>
          HttpResponse.json({
            ...ahaImported,
            added: [],
            changed: [],
            unchanged: ["F:aha.name"],
            source: null,
          }),
        ),
      ],
    });

    await user.click(importButton());
    await imported();
    expect(within(dialog).getByRole("status")).toHaveTextContent("Nothing new in this row");
  });

  it.each([
    ["a refusal with a reason", 422, "not a .csv or .xlsx export", "Not a .csv or .xlsx export."],
    [
      "a file over the limit",
      413,
      "the file is larger than 10 MB",
      "The file is larger than 10 MB.",
    ],
    ["a server error", 500, "boom", "Try again."],
  ])(
    "when the upload fails with %s, it says so and the file can be changed",
    async (_, status, detail, reason) => {
      const { user, trigger, calls } = await openImport({
        overrides: [
          http.post("*/api/aha/preview", () => HttpResponse.json({ detail }, { status })),
        ],
      });
      await user.click(trigger);
      const dialog = await screen.findByRole("dialog", { name: "Import from Aha!" });
      await user.upload(within(dialog).getByLabelText(/Drag and drop or select/), exportFile());

      expect(await within(dialog).findByRole("alert")).toHaveTextContent(
        `Could not upload file. ${reason}`,
      );
      expect(within(dialog).getByLabelText(/Drag and drop or select/)).toBeEnabled();
      expect(callsTo(calls, "/api/aha/import")).toEqual([]);
    },
  );

  it("names the missing ID columns when an export has neither, instead of the raw reason", async () => {
    const { user, trigger } = await openImport({
      overrides: [
        http.post("*/api/aha/preview", () =>
          HttpResponse.json(missingColumnsBody, { status: 422 }),
        ),
      ],
    });
    await user.click(trigger);
    const dialog = await screen.findByRole("dialog", { name: "Import from Aha!" });
    await user.upload(within(dialog).getByLabelText(/Drag and drop or select/), exportFile());

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "This export has no Solution ID or Solution reference # column. Add both columns to the Aha! export, then select the file again.",
    );
  });

  it("says when the file has no rows", async () => {
    const { user, trigger } = await openImport({ overrides: [noRowsPreview] });
    await user.click(trigger);
    const dialog = await screen.findByRole("dialog", { name: "Import from Aha!" });
    await user.upload(within(dialog).getByLabelText(/Drag and drop or select/), exportFile());

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "Could not read file. It has no rows to import.",
    );
  });

  it("keeps the review open with a plain error when the import is refused", async () => {
    const { dialog, user, importButton } = await review({
      overrides: [
        http.post("*/api/aha/import", () =>
          HttpResponse.json({ detail: "the row has no values to import" }, { status: 422 }),
        ),
      ],
    });

    await user.click(importButton());
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "Could not import row. The row has no values to import.",
    );
    expect(within(dialog).getByRole("heading", { name: "Review the row" })).toBeInTheDocument();
    expect(importButton()).toBeEnabled();

    // The error is about the row that was showing, so another row starts clean.
    await user.selectOptions(within(dialog).getByRole("combobox", { name: "Select a row" }), "1");
    await waitFor(() => expect(within(dialog).getByText("Gadget")).toBeInTheDocument());
    expect(within(dialog).queryByRole("alert")).not.toBeInTheDocument();
  });

  it("names the sheet, and stays on the current one, when a sheet has no rows", async () => {
    const { dialog, user } = await review({
      overrides: [
        http.post("*/api/aha/preview", ({ request }) =>
          HttpResponse.json(
            new URL(request.url).searchParams.get("sheet") === "Epics"
              ? { ...ahaPreview(), selected: null }
              : ahaPreview(),
          ),
        ),
      ],
    });

    await user.click(within(dialog).getByRole("tab", { name: "Epics" }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "Could not load sheet. It has no rows to import.",
    );
    expect(within(dialog).getByRole("tab", { name: "Features" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });

  it("shows progress while the file uploads and the row imports", async () => {
    const slow = (handler: () => Response) => async () => {
      await delay(100);
      return handler();
    };
    const { user, trigger } = await openImport({
      overrides: [
        http.post(
          "*/api/aha/preview",
          slow(() => HttpResponse.json(ahaPreview())),
        ),
        http.post(
          "*/api/aha/import",
          slow(() => HttpResponse.json(ahaImported)),
        ),
      ],
    });
    await user.click(trigger);
    const start = await screen.findByRole("dialog", { name: "Import from Aha!" });
    await user.upload(within(start).getByLabelText(/Drag and drop or select/), exportFile());
    expect(await within(start).findByText("Uploading file...")).toBeInTheDocument();

    const dialog = await screen.findByRole("dialog", { name: "Review the row" });
    await user.click(within(dialog).getByRole("button", { name: "Import row" }));
    expect(await within(dialog).findByRole("button", { name: "Importing row..." })).toBeDisabled();
    await within(dialog).findByRole("heading", { name: "Row imported" });
  });

  it("accepts a file dropped on the dialog", async () => {
    const { trigger, user } = await openImport();
    await user.click(trigger);
    const dialog = await screen.findByRole("dialog", { name: "Import from Aha!" });
    const zone = within(dialog).getByLabelText(/Drag and drop or select/).parentElement!;

    fireEvent.drop(zone, { dataTransfer: { files: [exportFile()] } });

    expect(await screen.findByRole("dialog", { name: "Review the row" })).toBeInTheDocument();
  });

  it("keeps focus in the dialog and returns it to the button that opened it", async () => {
    const { user, trigger } = await openImport();
    await user.click(trigger);
    const dialog = await screen.findByRole("dialog", { name: "Import from Aha!" });
    await waitFor(() => expect(dialog).toContainElement(document.activeElement as HTMLElement));

    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await waitFor(() => expect(trigger).toHaveFocus());
  });

  it.each([
    [
      "can read only",
      viewerMe,
      "/solutions",
      /You can read solutions but not create or import them/,
    ],
    [
      "can import but not change context",
      meWith("solution:read", "import:run"),
      "/solutions",
      /You can read solutions but not create or import them/,
    ],
    [
      "can change context but not import",
      meWith("solution:read", "context:write"),
      "/solutions",
      /You can add context but not import from Aha!/,
    ],
    [
      "can read a solution only",
      viewerMe,
      solutionPath,
      /You can read this solution but not change it/,
    ],
  ])("is disabled, with the reason, for a user who %s", async (_, me, path, reason) => {
    const { trigger } = await openImport({ me, path });

    expect(trigger).toBeDisabled();
    expect(trigger).toHaveAccessibleDescription(reason);
  });
});
