import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { delay, http, HttpResponse, type HttpHandler } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { LaunchImportResult, LaunchPreview } from "@/api/types";
import {
  launchDetailFixture,
  launchFixture,
  launchImported,
  launchPreview,
  missingColumnsBody,
  otherLaunchFixture,
  peytonMe,
  previewRow,
  priyaMe,
  viewerMe,
} from "@/test/fixtures";
import {
  catalogHandlers,
  importHandlers,
  importWorld,
  launchHandlers,
  launchWorld,
  sessionHandlers,
  type Call,
  type ImportWorld,
  type LaunchWorld,
} from "@/test/handlers";
import { nodeFile, useNodeFormData } from "@/test/multipart";
import { renderApp } from "@/test/renderApp";
import { server } from "@/test/server";

// Uploads need Node's own FormData and File (see `multipart.ts`).
beforeEach(useNodeFormData);
afterEach(() => vi.unstubAllGlobals());

const exportFile = () => nodeFile("launches.csv", "Solution ID\n1", "text/csv");
const callsTo = (calls: Call[], path: string) => calls.filter((call) => call.path === path);
const MISSING_COLUMNS = http.post("*/api/aha/launch-preview", () =>
  HttpResponse.json(missingColumnsBody, { status: 422 }),
);

/** Open the app at `path` as `me` and wait for the Import from Aha! button. `extra` handlers go first. */
async function open({
  me = priyaMe,
  path = "/",
  world = importWorld(),
  launches = launchWorld(),
  extra = [],
}: {
  me?: typeof priyaMe;
  path?: string;
  world?: ImportWorld;
  launches?: LaunchWorld;
  extra?: HttpHandler[];
} = {}) {
  const calls: Call[] = [];
  server.use(
    ...extra,
    ...sessionHandlers({ me }),
    ...catalogHandlers(),
    ...launchHandlers(launches, calls),
    ...importHandlers(world, calls),
  );
  const rendered = renderApp(path);
  const trigger = await screen.findByRole(
    "button",
    { name: "Import from Aha!" },
    { timeout: 5000 },
  );
  return { ...rendered, calls, trigger };
}

type Opened = Awaited<ReturnType<typeof open>>;

/** Open the dialog and upload a file: step 1 with the file read. */
async function upload(opened: Opened) {
  await opened.user.click(opened.trigger);
  const dialog = await screen.findByRole("dialog", { name: "Import from Aha!" });
  await opened.user.upload(within(dialog).getByLabelText(/Drag and drop or select/), exportFile());
  await within(dialog).findByText(/launches\.csv: /);
  return dialog;
}

/** Press Next and wait for the step with this title. */
async function next(opened: Opened, title: string) {
  const dialog = screen.getByRole("dialog");
  await opened.user.click(within(dialog).getByRole("button", { name: "Next" }));
  return screen.findByRole("dialog", { name: title });
}

const toMatch = async (opened: Opened) => {
  await upload(opened);
  return next(opened, "Match launches");
};
/**
 * A near match has no default (ADR-0011): Next stays off until the person sets it. Most tests want what
 * the wizard did before, a new launch, so this sets every group that is still undecided to that.
 */
async function decideUndecided(opened: Opened, match: HTMLElement) {
  for (const select of within(match).queryAllByRole("combobox")) {
    if ((select as HTMLSelectElement).value === "") {
      await opened.user.selectOptions(select, "create");
    }
  }
}
const toReview = async (opened: Opened) => {
  await decideUndecided(opened, await toMatch(opened));
  return next(opened, "Review solutions");
};
const toConfirm = async (opened: Opened) => {
  await toReview(opened);
  return next(opened, "Ready to import");
};

const launchSelect = (dialog: HTMLElement, value: string) =>
  within(dialog).getByRole("combobox", { name: `Select a launch for ${value}` });
const rowsTable = (dialog: HTMLElement, group: string) =>
  within(dialog).getByRole("table", { name: `Rows from ${group}` });
const rowCheckbox = (dialog: HTMLElement, label: string) =>
  within(dialog).getByRole("checkbox", { name: `Import ${label}` });

describe("ImportWizard: choose a file", () => {
  it("stops at step 1 when the export has no Solution ID or reference # column", async () => {
    const opened = await open({ extra: [MISSING_COLUMNS] });
    await opened.user.click(opened.trigger);
    const dialog = await screen.findByRole("dialog", { name: "Import from Aha!" });
    await opened.user.upload(
      within(dialog).getByLabelText(/Drag and drop or select/),
      exportFile(),
    );

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "This export has no Solution ID or Solution reference # column. Add both columns to the Aha! export, then select the file again.",
    );
    expect(within(dialog).getByRole("button", { name: "Next" })).toBeDisabled();
    expect(screen.getByRole("heading", { name: "Import from Aha!" })).toBeInTheDocument();
  });

  it("names only the column that is missing", async () => {
    const opened = await open({
      extra: [
        http.post("*/api/aha/launch-preview", () =>
          HttpResponse.json(
            { ...missingColumnsBody, missing_required: ["Solution reference #"] },
            { status: 422 },
          ),
        ),
      ],
    });
    await opened.user.click(opened.trigger);
    const dialog = await screen.findByRole("dialog", { name: "Import from Aha!" });
    await opened.user.upload(
      within(dialog).getByLabelText(/Drag and drop or select/),
      exportFile(),
    );
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "This export has no Solution reference # column. Add it to the Aha! export, then select the file again.",
    );
  });

  it("gives any other failure the usual error sentence", async () => {
    const opened = await open({
      extra: [
        http.post("*/api/aha/launch-preview", () =>
          HttpResponse.json({ detail: "not a .csv or .xlsx export" }, { status: 422 }),
        ),
      ],
    });
    await opened.user.click(opened.trigger);
    const dialog = await screen.findByRole("dialog", { name: "Import from Aha!" });
    await opened.user.upload(
      within(dialog).getByLabelText(/Drag and drop or select/),
      exportFile(),
    );
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "Could not upload file. Not a .csv or .xlsx export.",
    );
  });

  it("ignores a file dropped while another is still being read", async () => {
    const opened = await open({
      extra: [
        // Holds the first read open, then falls through to the default handler.
        http.post("*/api/aha/launch-preview", async () => {
          await delay(150);
          return undefined;
        }),
      ],
    });
    await opened.user.click(opened.trigger);
    const dialog = await screen.findByRole("dialog", { name: "Import from Aha!" });
    const input = within(dialog).getByLabelText(/Drag and drop or select/);
    await opened.user.upload(input, exportFile());
    expect(within(dialog).getByText("Reading file...")).toBeInTheDocument();
    fireEvent.drop(input.parentElement!, {
      dataTransfer: { files: [nodeFile("second.csv", "Solution ID\n2", "text/csv")] },
    });

    await within(dialog).findByText(/launches\.csv: /);
    expect(within(dialog).queryByText(/second\.csv: /)).not.toBeInTheDocument();
    expect(callsTo(opened.calls, "/api/aha/launch-preview")).toHaveLength(1);
  });

  it("forgets the last file when the next one can't be read, so Next can't import the old one", async () => {
    let reads = 0;
    const opened = await open({
      extra: [
        // The first read falls through to the default handler; every later one is refused.
        http.post("*/api/aha/launch-preview", () => {
          reads += 1;
          return reads > 1 ? HttpResponse.json(missingColumnsBody, { status: 422 }) : undefined;
        }),
      ],
    });
    const dialog = await upload(opened);
    expect(within(dialog).getByRole("button", { name: "Next" })).toBeEnabled();

    await opened.user.upload(
      within(dialog).getByLabelText(/Drag and drop or select/),
      nodeFile("other.csv", "Name\n1", "text/csv"),
    );
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "This export has no Solution ID or Solution reference # column.",
    );
    expect(within(dialog).getByRole("button", { name: "Next" })).toBeDisabled();
    expect(within(dialog).queryByText(/launches\.csv: /)).toBeNull();
    expect(within(dialog).queryByText(/other\.csv: /)).toBeNull();
  });

  it("keeps the sheet that is showing when another sheet can't be read", async () => {
    let reads = 0;
    const sheet = (name: string) => ({
      name,
      row_count: 9,
      columns: [],
      missing_required: [],
      rows: [],
    });
    const opened = await open({
      world: importWorld({
        preview: { ...launchPreview, sheets: [sheet("Report"), sheet("Other")] },
      }),
      extra: [
        http.post("*/api/aha/launch-preview", () => {
          reads += 1;
          return reads > 1 ? HttpResponse.json({ detail: "boom" }, { status: 500 }) : undefined;
        }),
      ],
    });
    const dialog = await upload(opened);
    const sheets = within(dialog).getByRole("combobox", { name: "Select a sheet" });
    await opened.user.selectOptions(sheets, "Other");

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "Could not load sheet. Try again.",
    );
    // The select, the counts and Next all still describe the sheet that was read.
    expect(sheets).toHaveValue("Report");
    expect(within(dialog).getByText(/launches\.csv: /)).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Next" })).toBeEnabled();
  });

  it("reads every page of rows, so a file over one page is all there", async () => {
    const rows = Array.from({ length: 250 }, (_, i) => previewRow(i, `Solution ${i}`, "r1.2027"));
    const group = { ...launchPreview.groups[0]!, row_count: 250 };
    const opened = await open({
      world: importWorld({ preview: { ...launchPreview, groups: [group], rows } }),
    });
    await toConfirm(opened);

    const requests = callsTo(opened.calls, "/api/aha/launch-preview");
    expect(requests.map((call) => (call.body as { page: number }).page)).toEqual([1, 2]);
    expect(requests.every((call) => (call.body as { page_size: number }).page_size === 200)).toBe(
      true,
    );
    expect(screen.getByRole("button", { name: "Import 250 solutions" })).toBeEnabled();
  });
});

describe("ImportWizard: match launches", () => {
  it("groups the rows of launch_groups.csv and suggests, warns and skips as the API says", async () => {
    const opened = await open();
    const dialog = await toMatch(opened);
    const table = within(dialog).getByRole("table", { name: "Launch groups" });
    const groups = within(table).getAllByRole("row").slice(1);

    // R1.2027 and its other spelling are one group of four rows, going to the launch it matches.
    expect(groups).toHaveLength(6);
    expect(within(groups[0]!).getAllByRole("cell")[0]).toHaveTextContent("R1.2027");
    expect(within(groups[0]!).getByText("4 rows")).toBeInTheDocument();
    expect(launchSelect(dialog, "R1.2027")).toHaveValue(`launch:${launchFixture.id}`);

    // R1 2027 is a near match: a suggestion and a warning, but not an automatic merge.
    expect(within(groups[1]!).getByText("Naming warning")).toBeInTheDocument();
    expect(within(groups[1]!).getByText("Looks like R1.2027")).toBeInTheDocument();
    // It has no default: the select asks for a choice, and Next waits for it.
    expect(launchSelect(dialog, "R1 2027")).toHaveValue("");
    expect(within(groups[1]!).getByRole("option", { name: "Create launch R1 2027" })).toBeVisible();
    expect(within(dialog).getByRole("button", { name: "Next" })).toBeDisabled();

    // An off-pattern name warns and defaults to a new launch.
    expect(within(groups[2]!).getByText("Naming warning")).toBeInTheDocument();
    expect(launchSelect(dialog, "WF-R-5 2027 R!")).toHaveValue("create");

    // A backlog value and a blank are skipped, and neither is a launch name to warn about.
    expect(launchSelect(dialog, "Parking lot")).toHaveValue("skip");
    expect(launchSelect(dialog, "(None)")).toHaveValue("skip");
    expect(within(groups[3]!).queryByText("Naming warning")).not.toBeInTheDocument();
    expect(within(groups[4]!).queryByText("Naming warning")).not.toBeInTheDocument();
    expect(
      within(groups[4]!).queryByRole("option", { name: /Create launch/ }),
    ).not.toBeInTheDocument();
  });

  it("takes the suggestion in one click and offers to save the name", async () => {
    const opened = await open();
    const dialog = await toMatch(opened);

    await opened.user.click(
      within(dialog).getByRole("button", { name: "Use R1.2027 for R1 2027" }),
    );
    expect(launchSelect(dialog, "R1 2027")).toHaveValue(`launch:${launchFixture.id}`);
    expect(within(dialog).queryByText("Looks like R1.2027")).not.toBeInTheDocument();

    // Priya owns the launch, so the name can be saved; the group that already matches has no such box.
    const save = within(dialog).getByRole("checkbox", {
      name: "Save as an Aha! launch name for R1 2027",
    });
    await waitFor(() => expect(save).toBeEnabled());
    await opened.user.click(save);
    expect(save).toBeChecked();
    expect(within(dialog).getAllByRole("checkbox")).toHaveLength(1);
  });

  it("disables saving a launch name for a member who isn't an owner", async () => {
    const opened = await open({ me: peytonMe });
    const dialog = await toMatch(opened);
    await opened.user.click(
      within(dialog).getByRole("button", { name: "Use R1.2027 for R1 2027" }),
    );

    const save = within(dialog).getByRole("checkbox", {
      name: "Save as an Aha! launch name for R1 2027",
    });
    await waitFor(() =>
      expect(within(dialog).getByText(/Only a launch owner can save a launch name/)).toBeVisible(),
    );
    expect(save).toBeDisabled();
    // The group's name has spaces in it; the checkbox must still point at its note.
    expect(save).toHaveAccessibleDescription(/Only a launch owner can save a launch name/);
  });

  it("can't go on while every group is skipped", async () => {
    const opened = await open();
    const dialog = await toMatch(opened);
    for (const value of ["R1.2027", "R1 2027", "WF-R-5 2027 R!", "R2.2027"]) {
      await opened.user.selectOptions(launchSelect(dialog, value), "skip");
    }
    expect(within(dialog).getByRole("button", { name: "Next" })).toBeDisabled();
    expect(within(dialog).getByText(/Every group is set to skip/)).toBeInTheDocument();
  });

  it("won't go on until a near match is set, and says which one", async () => {
    const opened = await open();
    const dialog = await toMatch(opened);

    expect(launchSelect(dialog, "R1 2027")).toHaveValue("");
    expect(within(dialog).getByRole("button", { name: "Next" })).toBeDisabled();
    expect(within(dialog).getByRole("status")).toHaveTextContent(
      "Choose a launch, create one or skip for R1 2027.",
    );
    // The disabled button points at that line, so a screen reader hears why it is off.
    expect(within(dialog).getByRole("button", { name: "Next" })).toHaveAccessibleDescription(
      /Choose a launch, create one or skip for R1 2027/,
    );

    // Any answer counts: a new launch, skipping it, or the launch it looks like.
    for (const choice of ["create", "skip", `launch:${launchFixture.id}`]) {
      await opened.user.selectOptions(launchSelect(dialog, "R1 2027"), choice);
      expect(within(dialog).getByRole("button", { name: "Next" })).toBeEnabled();
      expect(within(dialog).queryByText(/Choose a launch, create one or skip/)).toBeNull();
    }
  });

  it("sends the choice made for a near match, not a default", async () => {
    const opened = await open();
    const match = await toMatch(opened);
    await opened.user.selectOptions(launchSelect(match, "R1 2027"), "skip");
    await next(opened, "Review solutions");
    const confirm = await next(opened, "Ready to import");
    await opened.user.click(
      within(confirm).getByRole("button", { name: /^Import \d+ solutions?$/ }),
    );
    await screen.findByRole("dialog", { name: "What this import changed" });

    const [call] = callsTo(opened.calls, "/api/aha/launch-import");
    const groups = (call!.body as { groups: Array<{ aha_value: string; target: unknown }> }).groups;
    expect(groups.find((group) => group.aha_value === "R1 2027")?.target).toBe("skip");
  });

  it("matches a launch the person is not on the team of, like any other", async () => {
    // Every launch is open to every signed-in person (ADR-0011): the group goes to the launch it names.
    const opened = await open({ me: peytonMe });
    const dialog = await toMatch(opened);
    expect(launchSelect(dialog, "R1.2027")).toHaveValue(`launch:${launchFixture.id}`);
    expect(within(dialog).queryByText(/which you are not in/)).toBeNull();
  });
});

describe("ImportWizard: review solutions", () => {
  it("shows a table per group, each row's match, and the groups that are skipped", async () => {
    const opened = await open();
    const dialog = await toReview(opened);

    const r1 = rowsTable(dialog, "R1.2027");
    expect(within(r1).getAllByRole("row")).toHaveLength(5); // header and four rows
    const guided = within(r1).getByRole("row", { name: /Guided setup/ });
    expect(within(guided).getByText("New")).toBeInTheDocument();
    expect(within(guided).getByText("7100000000000000001")).toBeInTheDocument();
    expect(within(guided).getByText("SOL-1")).toBeInTheDocument();
    expect(within(guided).getByText("4 added")).toBeInTheDocument();
    const scheduled = within(r1).getByRole("row", { name: /Scheduled report email/ });
    expect(within(scheduled).getByText("Update")).toBeInTheDocument();
    expect(within(scheduled).getByText("1 changed")).toBeInTheDocument();

    expect(rowsTable(dialog, "R1 2027")).toBeInTheDocument();
    expect(rowsTable(dialog, "WF-R-5 2027 R!")).toBeInTheDocument();
    // Each group is a named region, though its name has spaces in it (the heading's ID can't come from it).
    expect(
      within(dialog).getByRole("region", { name: "New launch WF-R-5 2027 R!" }),
    ).toBeInTheDocument();
    expect(within(dialog).queryByRole("table", { name: "Rows from Parking lot" })).toBeNull();
    expect(
      within(dialog).getByText(/Skipped, not imported: Parking lot \(1 row\), \(None\) \(1 row\)/),
    ).toBeTruthy();
  });

  it("won't tick a conflict or a row with no Solution ID, and says why", async () => {
    const opened = await open();
    const dialog = await toReview(opened);

    for (const [label, badge, reason] of [
      [
        "Webhooks",
        "Conflict",
        "Its Solution ID and its reference # belong to different solutions.",
      ],
      [
        "Orphan row",
        "Missing Solution ID",
        "This row has no Solution ID or no Solution reference #.",
      ],
    ] as const) {
      const box = rowCheckbox(dialog, label);
      expect(box).toBeDisabled();
      expect(box).not.toBeChecked();
      const row = within(dialog).getByRole("row", { name: new RegExp(label) });
      expect(within(row).getByText(badge)).toBeInTheDocument();
      expect(within(row).getByText(reason)).toBeVisible();
      expect(box).toHaveAccessibleDescription(reason);
    }
    // A row that can be imported starts ticked.
    expect(rowCheckbox(dialog, "Guided setup")).toBeChecked();
  });

  it("shows a move with its checkbox, and a tier hint with its own", async () => {
    const opened = await open();
    const dialog = await toReview(opened);

    const bulk = within(dialog).getByRole("row", { name: /Bulk edit/ });
    expect(within(bulk).getByText("Moves from R1.2027")).toBeInTheDocument();
    expect(
      within(bulk).getByRole("checkbox", { name: "Move to this launch for Bulk edit" }),
    ).not.toBeChecked();
    const guided = within(dialog).getByRole("row", { name: /Guided setup/ });
    expect(
      within(guided).getByRole("checkbox", { name: "Set tier to Big for Guided setup" }),
    ).not.toBeChecked();
    // A row with no hint has no tier box.
    const status = within(dialog).getByRole("row", { name: /Status page/ });
    expect(within(status).queryByRole("checkbox", { name: /Set tier/ })).not.toBeInTheDocument();
  });

  it("reads a move again from the launch chosen in step 2, not the default", async () => {
    const opened = await open();
    const match = await toMatch(opened);
    // "Scheduled report email" lives in R1.2027: sent to R2.2027 it would move. "Bulk edit" lives there too and
    // the API says it moves (its group's default is R2.2027): sent to R1.2027 it would stay.
    await opened.user.selectOptions(
      launchSelect(match, "R1.2027"),
      `launch:${otherLaunchFixture.id}`,
    );
    await opened.user.selectOptions(launchSelect(match, "R2.2027"), `launch:${launchFixture.id}`);
    await decideUndecided(opened, match);
    const dialog = await next(opened, "Review solutions");

    const scheduled = within(dialog).getByRole("row", { name: /Scheduled report email/ });
    expect(within(scheduled).getByText("Moves from R1.2027")).toBeInTheDocument();
    const bulk = within(dialog).getByRole("row", { name: /Bulk edit/ });
    expect(within(bulk).queryByText(/Moves from/)).not.toBeInTheDocument();
    expect(within(bulk).queryByRole("checkbox", { name: /Move to this launch/ })).toBeNull();
  });

  it("pages and searches a large group on screen", async () => {
    const rows = Array.from({ length: 30 }, (_, i) =>
      previewRow(i, `Solution ${i + 1}`, "r1.2027"),
    );
    const group = { ...launchPreview.groups[0]!, row_count: 30 };
    const opened = await open({
      world: importWorld({ preview: { ...launchPreview, groups: [group], rows } }),
    });
    const dialog = await toReview(opened);

    expect(within(rowsTable(dialog, "R1.2027")).getAllByRole("row")).toHaveLength(26);
    expect(within(dialog).getByText("Rows 1–25 of 30")).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Previous page" })).toBeDisabled();
    await opened.user.click(within(dialog).getByRole("button", { name: "Next page" }));
    expect(within(dialog).getByText("Rows 26–30 of 30")).toBeInTheDocument();
    expect(within(rowsTable(dialog, "R1.2027")).getAllByRole("row")).toHaveLength(6);

    await opened.user.type(
      within(dialog).getByRole("searchbox", { name: "Search rows from R1.2027" }),
      "solution 30",
    );
    expect(within(rowsTable(dialog, "R1.2027")).getAllByRole("row")).toHaveLength(2);
    expect(within(dialog).queryByRole("navigation", { name: /Pages of rows/ })).toBeNull();
    // A ticked row on another page is still ticked: the choices live in the wizard, not in the page.
    await opened.user.clear(within(dialog).getByRole("searchbox"));
    expect(within(dialog).getByText("Rows 1–25 of 30")).toBeInTheDocument();
  });
});

describe("ImportWizard: import", () => {
  it("drops a ticked Save as an Aha! launch name when the group moves to a launch the person doesn't own", async () => {
    // Priya owns R1.2027 but is only a member of R2.2027, where the API would refuse the alias (and the import).
    const launches = launchWorld();
    launches.details[otherLaunchFixture.id] = {
      ...launches.details[otherLaunchFixture.id]!,
      members: [{ ...launchDetailFixture.members[0]!, role: "member" }],
    };
    const opened = await open({ launches });
    const match = await toMatch(opened);
    await opened.user.click(within(match).getByRole("button", { name: "Use R1.2027 for R1 2027" }));
    const save = within(match).getByRole("checkbox", {
      name: "Save as an Aha! launch name for R1 2027",
    });
    await waitFor(() => expect(save).toBeEnabled());
    await opened.user.click(save);
    expect(save).toBeChecked();

    await opened.user.selectOptions(
      launchSelect(match, "R1 2027"),
      `launch:${otherLaunchFixture.id}`,
    );
    // Not an owner of R2.2027: the box is off and disabled, and stays off when the group goes back.
    await waitFor(() => expect(save).toBeDisabled());
    expect(save).not.toBeChecked();
    await opened.user.click(within(match).getByRole("button", { name: /^Use R1\.2027 for/ }));
    await waitFor(() => expect(save).toBeEnabled());
    expect(save).not.toBeChecked();
    await opened.user.selectOptions(
      launchSelect(match, "R1 2027"),
      `launch:${otherLaunchFixture.id}`,
    );

    await next(opened, "Review solutions");
    const confirm = await next(opened, "Ready to import");
    expect(confirm).not.toHaveTextContent(/saving .* as a launch name/);
    await opened.user.click(
      within(confirm).getByRole("button", { name: /^Import \d+ solutions?$/ }),
    );
    await screen.findByRole("dialog", { name: "What this import changed" });

    const [call] = callsTo(opened.calls, "/api/aha/launch-import");
    const groups = (call!.body as { groups: Array<{ aha_value: string; save_alias: boolean }> })
      .groups;
    expect(groups.find((group) => group.aha_value === "R1 2027")).toMatchObject({
      target: { launch_id: otherLaunchFixture.id },
      save_alias: false,
    });
    expect(groups.some((group) => group.save_alias)).toBe(false);
  });

  it("sends the groups and the ticks, and sets a tier or a move only when asked", async () => {
    const opened = await open();
    const match = await toMatch(opened);
    await opened.user.click(within(match).getByRole("button", { name: "Use R1.2027 for R1 2027" }));
    const save = within(match).getByRole("checkbox", {
      name: "Save as an Aha! launch name for R1 2027",
    });
    await waitFor(() => expect(save).toBeEnabled());
    await opened.user.click(save);

    const review = await next(opened, "Review solutions");
    await opened.user.click(
      within(review).getByRole("checkbox", { name: "Set tier to Big for Guided setup" }),
    );
    await opened.user.click(
      within(review).getByRole("checkbox", { name: "Move to this launch for Bulk edit" }),
    );
    await opened.user.click(rowCheckbox(review, "Audit export")); // untick

    const confirm = await next(opened, "Ready to import");
    // A group left with no ticked row has no line.
    expect(within(confirm).getByText("2 solutions into R1.2027")).toBeInTheDocument();
    expect(
      within(confirm).getByText("1 solution into R1.2027, saving R1 2027 as a launch name"),
    ).toBeInTheDocument();
    expect(within(confirm).getByText("1 solution into R2.2027")).toBeInTheDocument();
    expect(within(confirm).queryByText(/WF-R-5/)).not.toBeInTheDocument();
    expect(within(confirm).getByText("1 tier set from the file")).toBeInTheDocument();
    await opened.user.click(
      within(confirm).getByRole("button", { name: /^Import \d+ solutions?$/ }),
    );
    await screen.findByRole("dialog", { name: "What this import changed" });

    const [call] = callsTo(opened.calls, "/api/aha/launch-import");
    expect(call!.body).toEqual({
      blob_key: "blob-launch",
      sheet: "Report",
      groups: [
        { aha_value: "R1.2027", target: { launch_id: launchFixture.id }, save_alias: false },
        { aha_value: "R1 2027", target: { launch_id: launchFixture.id }, save_alias: true },
        {
          aha_value: "WF-R-5 2027 R!",
          target: { create: { name: "WF-R-5 2027 R!" } },
          save_alias: false,
        },
        { aha_value: "Parking lot", target: "skip", save_alias: false },
        { aha_value: "", target: "skip", save_alias: false },
        { aha_value: "R2.2027", target: { launch_id: otherLaunchFixture.id }, save_alias: false },
      ],
      rows: [
        { index: 0, include: true, apply_tier: true, confirm_move: false },
        { index: 1, include: true, apply_tier: false, confirm_move: false },
        { index: 2, include: true, apply_tier: false, confirm_move: false },
        { index: 3, include: false, apply_tier: false, confirm_move: false },
        { index: 4, include: false, apply_tier: false, confirm_move: false },
        { index: 5, include: false, apply_tier: false, confirm_move: false },
        { index: 6, include: false, apply_tier: false, confirm_move: false },
        { index: 7, include: true, apply_tier: false, confirm_move: true },
        { index: 8, include: false, apply_tier: false, confirm_move: false },
      ],
      include_ignored: [],
      exclude: [],
    });
  });

  it("counts only what will be imported, and says an unconfirmed move is skipped", async () => {
    const opened = await open();
    const confirm = await toConfirm(opened);

    // Rows 0 to 3 import; the move isn't ticked, the conflict and the missing ID are blocked, two groups skip.
    expect(within(confirm).getByRole("button", { name: "Import 4 solutions" })).toBeEnabled();
    expect(
      within(confirm).getByText(
        /1 row would move a solution to another launch and is not ticked to move/,
      ),
    ).toBeInTheDocument();
    expect(within(confirm).queryByText(/tier set/)).not.toBeInTheDocument();
    expect(within(confirm).queryByText(/no longer carries/)).not.toBeInTheDocument();
  });

  it("says a re-import retires the facts the file no longer carries, and that their history stays", async () => {
    const retiring = (index: number) => ({ added: 0, changed: 0, retired: index, unchanged: 3 });
    const rows = launchPreview.rows.map((row) =>
      // Row 1 imports (2 retired). Row 4 is in a skipped group (5 retired) and must not be counted.
      row.index === 1
        ? { ...row, facts: retiring(2) }
        : row.index === 4
          ? { ...row, facts: retiring(5) }
          : row,
    );
    const opened = await open({ world: importWorld({ preview: { ...launchPreview, rows } }) });
    const confirm = await toConfirm(opened);
    expect(
      within(confirm).getByText(
        "2 facts the file no longer carries are retired. Their history stays.",
      ),
    ).toBeInTheDocument();
  });

  it("says Importing... while it runs, and keeps the step with the API's reason when it fails", async () => {
    const opened = await open({
      extra: [
        http.post("*/api/aha/launch-import", async () => {
          await delay(50);
          return HttpResponse.json(
            { detail: "a launch with this name already exists" },
            { status: 409 },
          );
        }),
      ],
    });
    const confirm = await toConfirm(opened);
    await opened.user.click(within(confirm).getByRole("button", { name: "Import 4 solutions" }));

    expect(await within(confirm).findByRole("button", { name: "Importing..." })).toBeDisabled();
    expect(await within(confirm).findByRole("alert")).toHaveTextContent(
      "Could not import solutions. A launch with this name already exists.",
    );
    expect(screen.getByRole("dialog", { name: "Ready to import" })).toBeInTheDocument();
    expect(within(confirm).getByRole("button", { name: "Import 4 solutions" })).toBeEnabled();
  });

  it("clears a failed import's error when the person goes back to change the choices", async () => {
    const opened = await open({
      extra: [
        http.post("*/api/aha/launch-import", () =>
          HttpResponse.json({ detail: "a launch with this name already exists" }, { status: 409 }),
        ),
      ],
    });
    const confirm = await toConfirm(opened);
    await opened.user.click(
      within(confirm).getByRole("button", { name: /^Import \d+ solutions?$/ }),
    );
    expect(await within(confirm).findByRole("alert")).toBeInTheDocument();

    await opened.user.click(within(confirm).getByRole("button", { name: "Back" }));
    await opened.user.click(
      within(await screen.findByRole("dialog", { name: "Review solutions" })).getByRole("button", {
        name: "Next",
      }),
    );
    const again = await screen.findByRole("dialog", { name: "Ready to import" });
    expect(within(again).queryByRole("alert")).not.toBeInTheDocument();
  });

  it("starts no draft and sets no tier on its own", async () => {
    const opened = await open();
    const confirm = await toConfirm(opened);
    await opened.user.click(
      within(confirm).getByRole("button", { name: /^Import \d+ solutions$/ }),
    );
    await screen.findByRole("dialog", { name: "What this import changed" });

    const [call] = callsTo(opened.calls, "/api/aha/launch-import");
    const rows = (call!.body as { rows: Array<{ apply_tier: boolean }> }).rows;
    expect(rows.some((row) => row.apply_tier)).toBe(false);
    expect(
      opened.calls.filter((c) => c.path.includes("generate") || c.path.endsWith("/tier")),
    ).toEqual([]);
  });
});

describe("ImportWizard: what this import changed", () => {
  async function imported(result: LaunchImportResult = launchImported, preview?: LaunchPreview) {
    const opened = await open({
      world: importWorld({ result, ...(preview ? { preview } : {}) }),
    });
    const confirm = await toConfirm(opened);
    await opened.user.click(
      within(confirm).getByRole("button", { name: /^Import \d+ solutions?$/ }),
    );
    const dialog = await screen.findByRole("dialog", { name: "What this import changed" });
    return { ...opened, dialog };
  }

  it("matches the API's answer and opens each solution to its fact changes", async () => {
    const { dialog, user } = await imported();

    const totals = within(dialog).getByRole("list", { name: "Import totals" });
    expect(within(totals).getByText("Launches created: 0")).toBeInTheDocument();
    expect(within(totals).getByText("Solutions created: 1")).toBeInTheDocument();
    expect(within(totals).getByText("Solutions updated: 1")).toBeInTheDocument();
    expect(within(totals).getByText("Solutions with no changes: 0")).toBeInTheDocument();
    expect(within(totals).getByText("Solutions moved: 0")).toBeInTheDocument();
    expect(within(totals).getByText("Tiers set: 0")).toBeInTheDocument();
    expect(within(totals).getByText("Rows skipped: 0")).toBeInTheDocument();

    const report = await within(dialog).findByRole("list", { name: "Solutions in this import" });
    const summary = within(report).getByText("Scheduled report email").closest("summary")!;
    expect(summary).toHaveTextContent("Updated");
    expect(summary).toHaveTextContent("0 added, 1 changed, 1 retired");
    await user.click(summary);
    const facts = within(summary.closest("details")!).getByRole("list", { name: "Fact changes" });
    expect(within(facts).getByText("Reports by email.")).toBeInTheDocument();
    expect(within(facts).getByText("Reports by email, weekly.")).toBeInTheDocument();
    expect(within(facts).getByText("38% of the text changed")).toBeInTheDocument();
    expect(within(facts).getByText("Retired")).toBeInTheDocument();
    expect(within(facts).getByText("Looks good.")).toBeInTheDocument();
    // The wizard never says how big a change is in words: only the API's ratio, as a percentage.
    expect(dialog).not.toHaveTextContent(/minor|moderate|major/i);

    expect(within(dialog).getByRole("link", { name: "Open R1.2027" })).toHaveAttribute(
      "href",
      `/launches/${launchFixture.id}?tab=imports`,
    );
  });

  it("finds each launch from the API's answer, not from the name the person typed", async () => {
    // Row 3 is the only row of the "WF-R-5 2027 R!" group, which the wizard creates a launch for. The API
    // names that launch differently, so matching by name would find no launch and show no report.
    const { dialog } = await imported({
      ...launchImported,
      launches_created: [{ launch_id: "new-launch", name: "WF-R-5 2027" }],
      solutions_created: [{ index: 3, launch_id: "new-launch", solution_id: "sol-9" }],
      solutions_updated: [
        {
          index: 1,
          solution_id: "sol-2",
          linked: false,
          reference_changed: false,
          unchanged: false,
        },
      ],
      solutions_moved: [
        {
          index: 7,
          solution_id: "sol-8",
          from_launch_id: launchFixture.id,
          to_launch_id: otherLaunchFixture.id,
        },
      ],
    });

    // File order: the launch of row 1 (R1.2027, where it was matched), then row 3's new launch, then row 7's.
    expect(await within(dialog).findByRole("link", { name: "Open R1.2027" })).toBeInTheDocument();
    expect(within(dialog).getByRole("link", { name: "Open WF-R-5 2027" })).toHaveAttribute(
      "href",
      "/launches/new-launch?tab=imports",
    );
    const headings = within(dialog)
      .getAllByRole("heading", { level: 3 })
      .map((heading) => heading.textContent);
    expect(headings).toEqual(["R1.2027", "WF-R-5 2027", otherLaunchFixture.name]);
  });

  it("lists the rows the import skipped, with the reasons, and what it created", async () => {
    const { dialog } = await imported({
      ...launchImported,
      launches_created: [{ launch_id: "new-launch", name: "WF-R-5 2027 R!" }],
      skipped: [{ index: 7, reason: "Moves from R1.2027; not confirmed" }],
    });
    expect(within(dialog).getByText("Launches created: 1")).toBeInTheDocument();
    expect(
      within(dialog).getByText(/Created WF-R-5 2027 R!\. You are the owner\./),
    ).toBeInTheDocument();
    expect(
      within(dialog).getByText("Bulk edit: Moves from R1.2027; not confirmed"),
    ).toBeInTheDocument();
  });

  it("shows every row as No changes on a second import of the same file, with no fact changes", async () => {
    const same: LaunchPreview = {
      ...launchPreview,
      rows: launchPreview.rows.map((row) =>
        row.blocked_reason
          ? row
          : {
              ...row,
              match: "unchanged",
              solution_id: row.solution_id ?? `sol-${row.index}`,
              moves: false,
              facts: { added: 0, changed: 0, retired: 0, unchanged: 4 },
            },
      ),
    };
    const opened = await open({
      world: importWorld({
        preview: same,
        result: {
          import_id: null,
          launches_created: [],
          solutions_created: [],
          solutions_updated: [0, 1, 2, 3].map((index) => ({
            index,
            solution_id: `sol-${index}`,
            linked: false,
            reference_changed: false,
            unchanged: true,
          })),
          solutions_moved: [],
          tiers_set: [],
          tiers_not_applied: [],
          skipped: [],
        },
      }),
    });
    const review = await toReview(opened);
    const r1 = rowsTable(review, "R1.2027");
    for (const label of ["Guided setup", "Scheduled report email"]) {
      const row = within(r1).getByRole("row", { name: new RegExp(label) });
      expect(within(row).getByText("No changes")).toBeInTheDocument();
      expect(within(row).getByText("No fact changes")).toBeInTheDocument();
    }

    const confirm = await next(opened, "Ready to import");
    await opened.user.click(
      within(confirm).getByRole("button", { name: /^Import \d+ solutions?$/ }),
    );
    const dialog = await screen.findByRole("dialog", { name: "What this import changed" });
    expect(within(dialog).getByText("Solutions with no changes: 4")).toBeInTheDocument();
    expect(within(dialog).getByText(/Nothing changed/)).toBeInTheDocument();
    expect(dialog).toHaveTextContent("Every imported row already had these values.");
    // There is no import record to read, so there is no report to open.
    expect(
      within(dialog).queryByRole("list", { name: "Solutions in this import" }),
    ).not.toBeInTheDocument();
  });

  it("doesn't say the rows already had these values when the server skipped every row", async () => {
    const { dialog } = await imported({
      import_id: null,
      launches_created: [],
      solutions_created: [],
      solutions_updated: [],
      solutions_moved: [],
      tiers_set: [],
      tiers_not_applied: [],
      skipped: [{ index: 0, reason: "Repeated Solution ID in the file" }],
    });
    expect(within(dialog).getByText(/Nothing changed\./)).toBeInTheDocument();
    expect(dialog).not.toHaveTextContent(/already had these values/);
    expect(within(dialog).getByText(/Repeated Solution ID in the file/)).toBeInTheDocument();
  });
});

describe("ImportWizard: from a launch page", () => {
  const launchPath = `/launches/${launchFixture.id}`;

  it("asks only for the groups that name this launch", async () => {
    const opened = await open({ path: launchPath });
    const dialog = await toMatch(opened);

    const [call] = callsTo(opened.calls, "/api/aha/launch-preview");
    expect((call!.body as { launch_id: string }).launch_id).toBe(launchFixture.id);
    const groups = within(within(dialog).getByRole("table", { name: "Launch groups" }))
      .getAllByRole("row")
      .slice(1);
    expect(groups).toHaveLength(1);
    expect(within(groups[0]!).getAllByRole("cell")[0]).toHaveTextContent("R1.2027");
  });

  it("says when no row names the launch, and goes no further", async () => {
    const opened = await open({
      path: launchPath,
      world: importWorld({ preview: { ...launchPreview, groups: [], rows: [] } }),
    });
    const dialog = await upload(opened);
    expect(within(dialog).getByText(/No rows in this file name R1\.2027/)).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Next" })).toBeDisabled();
  });

  it("is on the dashboard without a launch filter", async () => {
    const opened = await open();
    await toMatch(opened);
    const [call] = callsTo(opened.calls, "/api/aha/launch-preview");
    expect((call!.body as { launch_id: string | null }).launch_id).toBeNull();
  });
});

describe("ImportWizard: access", () => {
  it("is disabled for a reader, and says why", async () => {
    const opened = await open({ me: viewerMe });
    expect(opened.trigger).toBeDisabled();
    expect(opened.trigger).toHaveAccessibleDescription(/You can read launches but not create them/);
  });
});

describe("ImportWizard: keyboard and headings", () => {
  it("gives every step a heading and moves focus to it on Next and Back", async () => {
    const opened = await open();
    await upload(opened);
    expect(screen.getByRole("heading", { name: "Import from Aha!" })).toBeInTheDocument();

    const match = await next(opened, "Match launches");
    expect(within(match).getByRole("heading", { name: "Match launches" })).toHaveFocus();
    await decideUndecided(opened, match);
    const review = await next(opened, "Review solutions");
    expect(within(review).getByRole("heading", { name: "Review solutions" })).toHaveFocus();
    const confirm = await next(opened, "Ready to import");
    expect(within(confirm).getByRole("heading", { name: "Ready to import" })).toHaveFocus();

    await opened.user.click(within(confirm).getByRole("button", { name: "Back" }));
    expect(await screen.findByRole("heading", { name: "Review solutions" })).toHaveFocus();
    await opened.user.click(screen.getByRole("button", { name: "Back" }));
    expect(await screen.findByRole("heading", { name: "Match launches" })).toHaveFocus();
  });

  it("keeps the choices when going back and forward", async () => {
    const opened = await open();
    const match = await toMatch(opened);
    await opened.user.selectOptions(launchSelect(match, "R1 2027"), "skip");
    await next(opened, "Review solutions");
    await opened.user.click(screen.getByRole("button", { name: "Back" }));
    const again = await screen.findByRole("dialog", { name: "Match launches" });
    expect(launchSelect(again, "R1 2027")).toHaveValue("skip");
  });

  it("returns focus to the button that opened it when closed", async () => {
    const opened = await open();
    await opened.user.click(opened.trigger);
    const dialog = await screen.findByRole("dialog", { name: "Import from Aha!" });
    await opened.user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(opened.trigger).toHaveFocus());
  });
});
