import { expect, test, type Locator, type Page } from "@playwright/test";
import { cellStatus, logInAs, logOut } from "./helpers";

// Freshness in the app (S38c, ADR-0010) on the e2e backend: the API and the worker, the mock LLM and the demo
// catalog. In the demo catalog the GTM Brief and the Release Digest are approved by the `pmm` role (Priya) only,
// so Peyton (`enablement`) can read them and defer or update them, but not keep them as they are.
//
// Priya imports an Aha! export into a new launch, sets Tier 3, drafts the GTM Brief and the Release Digest of
// both solutions and approves one Brief. The same export comes back with both descriptions changed. The mock
// model cites the first two facts of a prompt, and the description is the second of the Aha! facts, so every
// draft is now stale and nothing is queued (invariant 2). Then:
//   - the Imports tab lists, for each solution, the drafts that import made stale;
//   - the board reads "Needs update" with a severity, and the approved Brief "Approved, needs update";
//   - Peyton sees Keep disabled with the roles that can; Priya keeps the approved Brief and the approval stays;
//   - she defers one update (its cell reads "Deferred" and the "Needs update" view leaves it out);
//   - "Update drafts" over both solutions queues only what is left, and those cells return to ready for review;
//   - the new version can be compared with the first. The mock writes the same text each time, so the compare
//     shows "No differences": the redline's markers are covered by the component tests.

const HEADER =
  "Solution name,Product launch name,Solution ID,Solution reference #,Solution description";
const FILE = "e2e-freshness.csv";

function exportFile(stamp: number, launch: string, descriptions: [string, string]) {
  const row = (n: number, name: string, text: string) =>
    [name, launch, `${stamp}${String(n).padStart(6, "0")}`, `E2E-FRESH-${stamp}-${n}`, text].join(
      ",",
    );
  const lines = [
    HEADER,
    row(1, "Alpha one", descriptions[0]),
    row(2, "Alpha two", descriptions[1]),
  ];
  return { name: FILE, mimeType: "text/csv", buffer: Buffer.from(lines.join("\n")) };
}

/** Open the wizard from the page's button, upload the file and wait for step 1 to have read it. */
async function startImport(page: Page, file: ReturnType<typeof exportFile>) {
  await page.getByRole("button", { name: "Import from Aha!" }).first().click();
  const dialog = page.getByRole("dialog", { name: "Import from Aha!" });
  await dialog.getByLabel(/Drag and drop or select/).setInputFiles(file);
  await expect(dialog.getByText(new RegExp(`${FILE.replace(".", "\\.")}: `))).toBeVisible();
}

/** Make every group that is still undecided a new launch (the names are this run's own). */
async function createUndecidedGroups(dialog: Locator) {
  for (const select of await dialog.getByRole("combobox").all()) {
    if ((await select.inputValue()) === "") await select.selectOption("create");
  }
}

/** Move the wizard to its next step and wait for that step's heading to take focus. */
async function nextStep(page: Page, title: string) {
  await page.getByRole("dialog").getByRole("button", { name: "Next" }).click();
  const dialog = page.getByRole("dialog", { name: title });
  await expect(dialog.getByRole("heading", { name: title })).toBeFocused();
  return dialog;
}

/** Run the wizard from "Ready to import" to the result, and return the result dialog. */
async function finishImport(page: Page) {
  const ready = await nextStep(page, "Ready to import");
  await ready.getByRole("button", { name: "Import 2 solutions" }).click();
  return page.getByRole("dialog", { name: "What this import changed" });
}

const nav = (page: Page) => page.getByRole("navigation", { name: "Main" });
const board = (page: Page) => page.getByRole("table", { name: "Launch board" });
const rowOf = (page: Page, name: string) =>
  board(page).getByRole("row", { name: new RegExp(name) });
const freshnessOf = (page: Page) =>
  page.getByRole("region", { name: "What changed since this draft" });
/** The board's status filter: a labelled select whose values are the API's statuses ("" is all of them). */
const statusFilter = (page: Page) => page.getByRole("combobox", { name: "Status", exact: true });

test("an import makes drafts stale, and a team keeps, defers and updates them without losing an approval", async ({
  page,
}) => {
  test.setTimeout(300_000);
  const stamp = Date.now();
  const launch = `E2E Fresh ${stamp}`;

  // ---- Priya imports the export into a new launch, sets Tier 3 and drafts two assets for both solutions. ----
  await logInAs(page, "Priya Marketing");
  await startImport(page, exportFile(stamp, launch, ["Sends a weekly report.", "Sends a digest."]));
  await createUndecidedGroups(await nextStep(page, "Match launches"));
  await nextStep(page, "Review solutions");
  let result = await finishImport(page);
  await result.getByRole("link", { name: `Open ${launch}` }).click();
  await expect(page.getByRole("heading", { level: 1, name: launch })).toBeVisible();
  const launchUrl = page.url();

  await page.getByRole("tab", { name: "Solutions" }).click();
  for (const name of ["Alpha one", "Alpha two"]) {
    await page
      .getByRole("combobox", { name: `Select a tier for ${name}` })
      .selectOption({ label: "Tier 3" });
    await page.getByRole("button", { name: `Set tier for ${name}` }).click();
    await expect(
      page.getByRole("row", { name: new RegExp(name) }).getByText("Tier set to Tier 3"),
    ).toBeVisible();
  }

  await page.getByRole("tab", { name: "Board" }).click();
  await expect(board(page)).toBeVisible();
  await page.getByText("Assets to draft: all").click();
  await page.getByRole("checkbox", { name: "GTM Brief" }).check();
  await page.getByRole("checkbox", { name: "Release Digest" }).check();
  await page.getByRole("button", { name: "Draft missing assets" }).click();
  const draftDialog = page.getByRole("dialog", { name: "Draft 4 assets for 2 solutions?" });
  await draftDialog.getByRole("button", { name: "Draft 4 assets" }).click();
  await expect(page.getByText("Queued 4 drafts for 2 solutions.")).toBeVisible();
  for (const name of ["Alpha one", "Alpha two"]) {
    await expect(rowOf(page, name).getByRole("link", { name: cellStatus.ready })).toHaveCount(2, {
      timeout: 90_000,
    });
  }

  // Nothing is stale yet, so the board has no severity filter and no "Update drafts".
  await expect(page.getByRole("group", { name: "Filter by severity" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Update drafts" })).toHaveCount(0);

  // She approves Alpha one's GTM Brief.
  await rowOf(page, "Alpha one").getByRole("link", { name: cellStatus.ready }).first().click();
  await page
    .getByRole("tablist", { name: "Drafts" })
    .getByRole("tab", { name: "GTM Brief" })
    .click();
  await expect(freshnessOf(page).getByText("Up to date.")).toBeVisible();
  await page
    .getByRole("region", { name: "Review" })
    .getByRole("button", { name: "Approve draft" })
    .click();
  await expect(page.getByRole("note")).toContainText("Approved by Priya Marketing,");

  // ---- The export comes back with both descriptions changed, from the launch page. ----
  await page.goto(launchUrl);
  await startImport(
    page,
    exportFile(stamp, launch, [
      "Sends a weekly report by email, and a monthly summary by post to every account owner.",
      "Sends a digest each morning, with the five things that changed overnight in the workspace.",
    ]),
  );
  await nextStep(page, "Match launches");
  await nextStep(page, "Review solutions");
  result = await finishImport(page);
  await expect(result.getByText("Solutions updated: 2")).toBeVisible();
  await result.getByRole("link", { name: `Open ${launch}` }).click();

  // The Imports tab lists, for each solution, the drafts that this import made stale.
  await page
    .getByRole("button", { name: new RegExp(`^Show changes for ${FILE.replace(".", "\\.")}`) })
    .first()
    .click();
  const report = page.getByRole("list", { name: "Solutions in this import" });
  for (const name of ["Alpha one", "Alpha two"]) {
    const solution = report.getByRole("listitem").filter({ hasText: name }).first();
    await expect(solution).toContainText("2 drafts to update");
    await solution.getByText(name).first().click();
    const impact = solution.getByRole("list", { name: "Drafts that need an update" });
    await expect(impact).toContainText("GTM Brief");
    await expect(impact).toContainText("Release Digest");
    await expect(impact).toContainText("Facts this import changed: Solution description");
    await expect(impact.getByText(/^(Minor|Moderate|Major)$/)).toHaveCount(2);
  }

  // The board says so, with a severity, in each cell's name (the cell itself is an icon), and nothing was
  // queued by the import.
  await page.getByRole("tab", { name: "Board" }).click();
  const alphaOne = rowOf(page, "Alpha one");
  const alphaTwo = rowOf(page, "Alpha two");
  await expect(alphaOne.getByRole("link", { name: cellStatus.approvedNeedsUpdate() })).toHaveCount(
    1,
  );
  await expect(alphaOne.getByRole("link", { name: cellStatus.needsUpdate() })).toHaveCount(1);
  await expect(alphaTwo.getByRole("link", { name: cellStatus.needsUpdate() })).toHaveCount(2);
  await expect(page.getByText(/^Drafting \d+ assets?\./)).toHaveCount(0);
  await expect(page.getByRole("group", { name: "Filter by severity" })).toBeVisible();
  await logOut(page, "Priya Marketing");

  // ---- Peyton can read what changed and decide about the update, but can't keep a PMM draft as it is. ----
  await logInAs(page, "Peyton Enablement");
  await page.getByRole("link", { name: launch }).click();
  await alphaTwo.getByRole("link", { name: cellStatus.needsUpdate() }).first().click();
  const patView = freshnessOf(page);
  await expect(patView.getByText(/^Needs update · (Minor|Moderate|Major)/)).toBeVisible();
  const changes = patView.getByRole("list", { name: "Facts that changed" });
  await expect(changes).toContainText("Solution description");
  await expect(changes).toContainText("Old value");
  await expect(changes).toContainText("New value");
  await expect(changes).toContainText("Changed by Priya Marketing through an Aha! import");
  await expect(changes).toContainText(FILE);
  const keep = patView.getByRole("button", { name: "Keep current draft" });
  await expect(keep).toBeDisabled();
  await expect(keep).toHaveAccessibleDescription(
    "Only Product marketing can keep this draft as it is.",
  );
  await expect(patView.getByRole("button", { name: "Defer update" })).toBeEnabled();
  await logOut(page, "Peyton Enablement");

  // ---- Priya keeps the approved Brief as it is: it is up to date again, and still approved. ----
  await logInAs(page, "Priya Marketing");
  await page.getByRole("link", { name: launch }).click();
  await alphaOne.getByRole("link", { name: cellStatus.approvedNeedsUpdate() }).click();
  await expect(page.getByRole("note")).toContainText("Approved by Priya Marketing,");
  const view = freshnessOf(page);
  await view.getByRole("button", { name: "Keep current draft" }).click();
  const keepDialog = page.getByRole("dialog", { name: "Keep GTM Brief as it is?" });
  // The API needs a reason, so the button waits for one.
  await expect(keepDialog.getByRole("button", { name: "Keep current draft" })).toBeDisabled();
  await keepDialog
    .getByRole("textbox", { name: "Reason" })
    .fill("The wording change doesn't touch this brief.");
  await keepDialog.getByRole("button", { name: "Keep current draft" }).click();
  await expect(view.getByText("Draft kept as it is")).toBeVisible();
  await expect(view.getByText("Up to date.")).toBeVisible();
  await expect(view.getByRole("list", { name: "Keeps and deferrals" })).toContainText(
    "The wording change doesn't touch this brief.",
  );
  await expect(page.getByRole("note")).toContainText("Approved by Priya Marketing,");

  // The board follows with no reload: that cell is Approved again, and the other one is still waiting.
  await nav(page).getByRole("link", { name: "Home" }).click();
  await page.getByRole("link", { name: launch }).click();
  await expect(alphaOne.getByRole("link", { name: cellStatus.approvedNeedsUpdate() })).toHaveCount(
    0,
  );
  await expect(alphaOne.getByRole("link", { name: cellStatus.needsUpdate() })).toHaveCount(1);

  // ---- She defers one of Alpha two's updates: its cell says so, and the "Needs update" view leaves it out. ----
  await alphaTwo.getByRole("link", { name: cellStatus.needsUpdate() }).first().click();
  const deferView = freshnessOf(page);
  await deferView.getByRole("button", { name: "Defer update" }).click();
  const deferDialog = page.getByRole("dialog", { name: /^Defer the update to / });
  await deferDialog.getByRole("textbox", { name: "Reason (optional)" }).fill("After the launch.");
  await deferDialog.getByRole("button", { name: "Defer update" }).click();
  await expect(deferView.getByRole("status")).toContainText("Update deferred");
  await expect(deferView.getByRole("button", { name: "Defer update" })).toBeDisabled();

  await nav(page).getByRole("link", { name: "Home" }).click();
  await page.getByRole("link", { name: launch }).click();
  await expect(alphaTwo.getByRole("link", { name: cellStatus.deferred })).toHaveCount(1);
  await expect(alphaTwo.getByRole("link", { name: cellStatus.needsUpdate() })).toHaveCount(1);
  await statusFilter(page).selectOption("needs_update");
  await expect(
    page.getByText("Drafts you deferred are not shown in this view. Select Deferred to see them."),
  ).toBeVisible();
  await statusFilter(page).selectOption("deferred");
  await expect(alphaOne).toHaveCount(0);
  await expect(alphaTwo).toBeVisible();
  // The filter is in the address, so it survives opening a solution and coming back through the breadcrumb.
  await expect(page).toHaveURL(/status=deferred/);
  await alphaTwo.getByRole("link", { name: cellStatus.deferred }).click();
  await page
    .getByRole("navigation", { name: "Breadcrumb" })
    .getByRole("link", { name: launch })
    .click();
  await expect(statusFilter(page)).toHaveValue("deferred");
  await expect(alphaOne).toHaveCount(0);
  await expect(alphaTwo).toBeVisible();
  await statusFilter(page).selectOption("");

  // ---- "Update drafts" over both solutions: the count first, then only the two that are left. ----
  await page.getByLabel("Severity to update").selectOption({ label: "Every stale draft" });
  await page.getByRole("button", { name: "Update drafts" }).click();
  const updateDialog = page.getByRole("dialog", { name: "Update 2 drafts for 2 solutions?" });
  await expect(updateDialog).toBeVisible();
  // Counting started nothing.
  await expect(page.getByText(/^Drafting \d+ assets?\./)).toHaveCount(0);
  await updateDialog.getByRole("button", { name: "Update 2 drafts" }).click();
  await expect(page.getByText("Queued 2 draft updates for 2 solutions.")).toBeVisible();

  // The worker writes them, and those cells are ready for review again. The kept approval and the deferred
  // draft were left alone.
  await expect(alphaOne.getByRole("link", { name: cellStatus.needsUpdate() })).toHaveCount(0, {
    timeout: 90_000,
  });
  await expect(alphaTwo.getByRole("link", { name: cellStatus.needsUpdate() })).toHaveCount(0, {
    timeout: 90_000,
  });
  await expect(page.getByText(/^Drafting \d+ assets?\./)).toHaveCount(0, { timeout: 90_000 });
  await expect(alphaOne.getByRole("link", { name: cellStatus.ready })).toHaveCount(1);
  await expect(alphaOne.getByRole("link", { name: cellStatus.approved })).toHaveCount(1);
  await expect(alphaTwo.getByRole("link", { name: cellStatus.ready })).toHaveCount(1);
  await expect(alphaTwo.getByRole("link", { name: cellStatus.deferred })).toHaveCount(1);

  // ---- The new version can be compared with the first. ----
  await alphaOne.getByRole("link", { name: cellStatus.ready }).click();
  await expect(page.getByText("Version 2", { exact: true })).toBeVisible();
  await expect(freshnessOf(page).getByText("Up to date.")).toBeVisible();
  const compare = page.getByRole("region", { name: "Compare versions" });
  await compare.getByLabel("Compare version 2 with").selectOption({ index: 1 });
  await expect(
    compare.getByText(
      /^(No differences between version 1 and version 2\.|From version 1 to version 2: )/,
    ),
  ).toBeVisible();
});
