import { expect, type Page } from "@playwright/test";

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
