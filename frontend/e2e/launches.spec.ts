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
