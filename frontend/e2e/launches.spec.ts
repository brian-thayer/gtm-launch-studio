import { expect, test } from "@playwright/test";
import { logInAs, logOut } from "./helpers";

// Launches are the unit a team works in (ADR-0010): the creator owns one, adds a member, the member sees it
// on the dashboard, and a person outside it gets "Launch not found" at its URL. The names of the people are
// the seeded dev users (config/dev_users.yaml). The launch name is unique per run, so a run against a
// database that already has launches (an API reused from scripts/dev.ps1) doesn't hit a name conflict. It
// doesn't follow any naming pattern, so the dialog also shows the API's warning.
test("an owner creates a launch and adds a member; a person outside it can't open it", async ({
  page,
}) => {
  const launchName = `E2E launch ${Date.now()}`;

  // Priya creates the launch. The API warns about the name and still creates it.
  await logInAs(page, "Priya Marketing");
  await page.getByRole("button", { name: "Create launch" }).first().click();
  const dialog = page.getByRole("dialog", { name: "Create launch" });
  await dialog.getByRole("textbox", { name: "Name" }).fill(launchName);
  await dialog.getByRole("button", { name: "Create launch" }).click();
  const created = page.getByRole("dialog", { name: "Launch created" });
  await expect(created.getByRole("list", { name: "Name warnings" })).toBeVisible();
  await created.getByRole("link", { name: "Open launch" }).click();
  await expect(page.getByRole("heading", { level: 1, name: launchName })).toBeVisible();
  const launchUrl = page.url();

  // She adds Pat as a member, picking the name from the search.
  await page.getByRole("tab", { name: "Team" }).click();
  await page.getByRole("combobox", { name: "Select a person" }).fill("Pat");
  await page.getByRole("option", { name: /Pat Product/ }).click();
  await page.getByRole("button", { name: "Add member" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Pat Product added" })).toBeVisible();
  await expect(page.getByRole("table", { name: "Members" })).toContainText("Pat Product");
  await logOut(page, "Priya Marketing");

  // Pat sees the launch on the dashboard and opens it. A member can't change who is in it.
  await logInAs(page, "Pat Product");
  await page.getByRole("link", { name: launchName }).click();
  await expect(page.getByRole("heading", { level: 1, name: launchName })).toBeVisible();
  await expect(page.getByRole("button", { name: "Rename launch" })).toBeDisabled();
  await logOut(page, "Pat Product");

  // Val isn't a member: the launch isn't on the dashboard and its URL says "Launch not found".
  await logInAs(page, "Val Viewer");
  await expect(page.getByRole("heading", { name: "Your launches" })).toBeVisible();
  await expect(page.getByRole("link", { name: launchName })).toHaveCount(0);
  await page.goto(launchUrl);
  await expect(page.getByRole("heading", { name: "Launch not found" })).toBeVisible();
  await expect(page.getByRole("heading", { level: 1, name: launchName })).toHaveCount(0);
});

// One Aha! export, several launches (ADR-0010): the wizard matches each launch name, imports every row in one
// step and reports what changed. The export is built here so every run has its own launch names and Solution
// IDs (an API reused from scripts/dev.ps1 keeps its database). Importing it again changes nothing; changing a
// description and importing from the launch page reports that one fact.
const HEADER =
  "Solution name,Product launch name,Solution ID,Solution reference #,Solution description";

function exportFile(stamp: number, alpha: string, beta: string, alphaOneText: string) {
  const row = (n: number, name: string, launch: string, text: string) =>
    [name, launch, `${stamp}${String(n).padStart(6, "0")}`, `E2E-${stamp}-${n}`, text].join(",");
  const lines = [
    HEADER,
    row(1, "Alpha one", alpha, alphaOneText),
    row(2, "Alpha two", alpha, "Second description."),
    row(3, "Beta one", beta, "Third description."),
    row(4, "Backlog", "Parking lot", "Not a launch."),
  ];
  return { name: "e2e-launches.csv", mimeType: "text/csv", buffer: Buffer.from(lines.join("\n")) };
}

test("a team imports one export into two new launches, imports it again unchanged, then changes one fact", async ({
  page,
}) => {
  const stamp = Date.now();
  const alpha = `E2E Alpha ${stamp}`;
  const beta = `E2E Beta ${stamp}`;
  await logInAs(page, "Priya Marketing");

  /** Open the wizard from the page's button, upload the file and wait for step 1 to have read it. */
  const start = async (file: ReturnType<typeof exportFile>) => {
    await page.getByRole("button", { name: "Import from Aha!" }).first().click();
    const dialog = page.getByRole("dialog", { name: "Import from Aha!" });
    await dialog.getByLabel(/Drag and drop or select/).setInputFiles(file);
    await expect(dialog.getByText(/e2e-launches\.csv: /)).toBeVisible();
    return dialog;
  };
  const next = async (title: string) => {
    await page.getByRole("dialog").getByRole("button", { name: "Next" }).click();
    const dialog = page.getByRole("dialog", { name: title });
    await expect(dialog.getByRole("heading", { name: title })).toBeFocused();
    return dialog;
  };

  // First import, from Home: the two launch names become two new launches, and the backlog value is skipped.
  await start(exportFile(stamp, alpha, beta, "First description."));
  let dialog = await next("Match launches");
  const groupSelect = (name: string) =>
    dialog.getByRole("combobox", { name: `Select a launch for ${name}` });
  await expect(groupSelect(alpha)).toHaveValue("create");
  await expect(groupSelect(beta)).toHaveValue("create");
  await expect(groupSelect("Parking lot")).toHaveValue("skip");
  dialog = await next("Review solutions");
  const alphaRows = dialog.getByRole("table", { name: `Rows from ${alpha}` });
  await expect(alphaRows.getByText("New")).toHaveCount(2);
  dialog = await next("Ready to import");
  await dialog.getByRole("button", { name: "Import 3 solutions" }).click();
  dialog = page.getByRole("dialog", { name: "What this import changed" });
  await expect(dialog.getByText("Launches created: 2")).toBeVisible();
  await expect(dialog.getByText("Solutions created: 3")).toBeVisible();
  await expect(dialog.getByRole("list", { name: "Solutions in this import" })).toHaveCount(2);

  // The link opens the first launch on its Imports tab, which lists the import.
  await dialog.getByRole("link", { name: `Open ${alpha}` }).click();
  await expect(page.getByRole("heading", { level: 1, name: alpha })).toBeVisible();
  const history = page.getByRole("table", { name: "Imports" });
  await expect(history.getByRole("row")).toHaveCount(2); // the header and one import
  await expect(history).toContainText("Priya Marketing");
  await expect(history).toContainText("e2e-launches.csv");
  const launchUrl = page.url();

  // The same file again, from Home: both launches are matched, every row says "No changes", nothing is written.
  await page.goto("/");
  await start(exportFile(stamp, alpha, beta, "First description."));
  dialog = await next("Match launches");
  await expect(groupSelect(alpha)).toHaveValue(/^launch:/);
  await expect(groupSelect(beta)).toHaveValue(/^launch:/);
  dialog = await next("Review solutions");
  await expect(
    dialog.getByRole("table", { name: `Rows from ${alpha}` }).getByText("No changes"),
  ).toHaveCount(2);
  await expect(
    dialog.getByRole("table", { name: `Rows from ${beta}` }).getByText("No changes"),
  ).toHaveCount(1);
  dialog = await next("Ready to import");
  await dialog.getByRole("button", { name: "Import 3 solutions" }).click();
  dialog = page.getByRole("dialog", { name: "What this import changed" });
  await expect(dialog.getByText("Solutions with no changes: 3")).toBeVisible();
  await expect(dialog.getByText(/Nothing changed/)).toBeVisible();
  await dialog.getByRole("button", { name: "Close" }).first().click();

  // One description changes, and the import starts from the launch page: only that launch's group is offered.
  await page.goto(launchUrl);
  await start(exportFile(stamp, alpha, beta, "A longer first description, now with more detail."));
  dialog = await next("Match launches");
  await expect(dialog.getByRole("table", { name: "Launch groups" }).getByRole("row")).toHaveCount(
    2,
  );
  dialog = await next("Review solutions");
  const row = (name: string) =>
    dialog.getByRole("table", { name: `Rows from ${alpha}` }).getByRole("row", { name });
  await expect(row("Alpha one")).toContainText("Update");
  await expect(row("Alpha one")).toContainText("1 changed");
  await expect(row("Alpha two")).toContainText("No changes");
  dialog = await next("Ready to import");
  await dialog.getByRole("button", { name: "Import 2 solutions" }).click();
  dialog = page.getByRole("dialog", { name: "What this import changed" });
  await expect(dialog.getByText("Solutions updated: 1")).toBeVisible();
  await dialog.getByText("Alpha one").first().click();
  await expect(dialog.getByRole("list", { name: "Fact changes" })).toContainText("Changed");
  await expect(dialog.getByRole("list", { name: "Fact changes" })).toContainText(
    "% of the text changed",
  );
  await dialog.getByRole("link", { name: `Open ${alpha}` }).click();

  // The launch now has two imports, newest first, and the second opens to its change.
  await expect(page.getByRole("table", { name: "Imports" }).getByRole("row")).toHaveCount(3);
  await page
    .getByRole("button", { name: /^Show changes for e2e-launches\.csv/ })
    .first()
    .click();
  await expect(page.getByRole("list", { name: "Solutions in this import" })).toBeVisible();
});
