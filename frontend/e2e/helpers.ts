import { expect, type Locator, type Page } from "@playwright/test";

/** Log in through the dev login page as the seeded user with this display name (config/dev_users.yaml). */
export async function logInAs(page: Page, displayName: string) {
  await page.goto("/login");
  await page.getByRole("button", { name: `Log in as ${displayName}` }).click();
  await expect(page.getByRole("banner").getByRole("button", { name: displayName })).toBeVisible();
}

/** Log out from the user menu in the sidebar. */
export async function logOut(page: Page, displayName: string) {
  await page.getByRole("banner").getByRole("button", { name: displayName }).click();
  await page.getByRole("menuitem", { name: "Log out" }).click();
  await expect(page).toHaveURL(/\/login$/);
}

// ---- The Aha! import wizard (S27d). Shared by the specs that import a file from the dashboard or a launch.

export type ImportFile = { name: string; mimeType: string; buffer: Buffer };

/** Open the wizard from the page's first "Import from Aha!" button, upload the file and wait for step 1 to read it. */
export async function startImport(page: Page, file: ImportFile) {
  await page.getByRole("button", { name: "Import from Aha!" }).first().click();
  const dialog = page.getByRole("dialog", { name: "Import from Aha!" });
  await dialog.getByLabel(/Drag and drop or select/).setInputFiles(file);
  await expect(dialog.getByText(new RegExp(`${file.name.replaceAll(".", "\\.")}: `))).toBeVisible();
}

/** Make every group that is still undecided (a near match has no default) a new launch. */
export async function createUndecidedGroups(dialog: Locator) {
  for (const select of await dialog.getByRole("combobox").all()) {
    if ((await select.inputValue()) === "") await select.selectOption("create");
  }
}

/** Move the wizard to its next step and wait for that step's heading to take focus. */
export async function nextStep(page: Page, title: string) {
  await page.getByRole("dialog").getByRole("button", { name: "Next" }).click();
  const dialog = page.getByRole("dialog", { name: title });
  await expect(dialog.getByRole("heading", { name: title })).toBeFocused();
  return dialog;
}

/** From "Ready to import", import `count` solutions and return the result dialog. */
export async function finishImport(page: Page, count: number) {
  const ready = await nextStep(page, "Ready to import");
  await ready.getByRole("button", { name: `Import ${count} solutions` }).click();
  return page.getByRole("dialog", { name: "What this import changed" });
}
