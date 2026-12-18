import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test } from "@playwright/test";
import { logInAs } from "./helpers";

// The whole generate-first slice on the e2e backend (e2e/backend.mjs): the API and the worker, the mock LLM
// and the demo catalog. Every draft the mock writes cites the snapshot's first fact.
const repoRoot = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const ahaExport = join(repoRoot, "fixtures", "demo", "aha", "aha_list_features.csv");
const prd = join(repoRoot, "fixtures", "demo", "prds", "ai-proactive-outreach.md");
const LOCAL_HOSTS = new Set(["localhost", "127.0.0.1"]);

test("import, add context, set a tier, generate and read the drafts", async ({ page }) => {
  // Nothing may leave the machine: any request to another host fails the test.
  const outside: string[] = [];
  await page.context().route(
    (url) => !LOCAL_HOSTS.has(url.hostname),
    (route) => {
      outside.push(route.request().url());
      return route.abort();
    },
  );

  await logInAs(page, "Priya Marketing"); // a holder of the tier decider's approver role: only that role sets a tier (S36)
  await page
    .getByRole("navigation", { name: "Main" })
    .getByRole("link", { name: "Solutions" })
    .click();

  // Import one Aha! row into a new solution.
  await page.getByRole("button", { name: "Import from Aha!" }).first().click();
  const dialog = page.getByRole("dialog");
  await dialog
    .getByLabel("Drag and drop or select an Aha! export (.csv, .xlsx)")
    .setInputFiles(ahaExport);
  await expect(dialog.getByRole("heading", { name: "Review the row" })).toBeVisible();
  await dialog.getByRole("radio", { name: "Create solution" }).check();
  await dialog.getByRole("button", { name: "Import row" }).click();
  await expect(dialog.getByRole("heading", { name: "Row imported" })).toBeVisible();
  await dialog.getByRole("link", { name: "Open solution" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Agent Mobile App" })).toBeVisible();

  // Add a note and a document.
  await page.getByRole("textbox", { name: "Note" }).fill("Beta customers want it before March.");
  await page.getByRole("button", { name: "Add note" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Note added" })).toBeVisible();
  await page.getByLabel("Select a document").setInputFiles(prd);
  await page.getByRole("button", { name: "Upload document" }).click();
  await expect(
    page.getByRole("table", { name: "Facts from ai-proactive-outreach.md" }),
  ).toBeVisible();

  // Set a tier, then generate (the tier alone starts nothing).
  await page.getByRole("tab", { name: "Plan" }).click();
  await page.getByRole("combobox", { name: "Select a tier" }).selectOption({ label: "Tier 3" });
  await page.getByRole("button", { name: "Set tier" }).click();
  await expect(page.getByText("Tier set to Tier 3")).toBeVisible();
  // The worker on this stack writes mock drafts (S46e): the shell says so, and Generate asks for nothing extra.
  await expect(page.getByText("Drafts: mock model (placeholder text, free)")).toBeVisible();
  await expect(page.getByText("Mock mode: drafts are placeholder text.").first()).toBeVisible();
  await page.getByRole("button", { name: "Generate drafts" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  // "3/3 drafts ready": every job is done (the same number twice), not just the first ones.
  const allReady = page.getByText(/^(\d+)\/\1 drafts ready$/);
  await expect(allReady).toBeVisible({ timeout: 60_000 });
  const count = Number((await allReady.textContent())?.split("/")[0]);
  expect(count).toBeGreaterThan(0);

  // Every draft is labelled as not approved and cites fact IDs. Nothing is approved until someone does it in
  // the draft's review panel (review.spec.ts), so nothing says so.
  await page.getByRole("tab", { name: "Drafts" }).click();
  const drafts = page.getByRole("tablist", { name: "Drafts" }).getByRole("tab");
  await expect(drafts).toHaveCount(count); // the list is read again when the last job finishes
  for (let index = 0; index < count; index++) {
    await drafts.nth(index).click();
    await expect(page.getByRole("note")).toContainText("Draft, not approved");
    await expect(
      page.getByText("Mock draft: placeholder text, not written by a model"),
    ).toBeVisible();
    const citations = page.getByRole("region", { name: "Citations" });
    await expect(citations.getByText(/^F:/).first()).toBeVisible();
  }
  await expect(page.getByText(/Approved by/)).toHaveCount(0);

  // The asset pack: counted by status, and a zip comes down from the link (a zip starts with "PK").
  const pack = page.getByRole("region", { name: "Asset pack" });
  await expect(pack.getByRole("list", { name: "Drafts by status" })).toContainText(
    `Draft, not approved: ${count}`,
  );
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    pack.getByRole("link", { name: "Download pack", exact: true }).click(),
  ]);
  expect(download.suggestedFilename()).toMatch(/-pack\.zip$/);
  expect(
    readFileSync(await download.path())
      .subarray(0, 2)
      .toString(),
  ).toBe("PK");
  await expect(page.getByText(/Approved by/)).toHaveCount(0);

  expect(outside).toEqual([]);
});
