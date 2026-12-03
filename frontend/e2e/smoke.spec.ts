import { expect, test } from "@playwright/test";
import { logInAs } from "./helpers";

// Every page but /login needs a session now, so the smoke checks log in first.
test("home page renders the app shell", async ({ page }) => {
  await logInAs(page, "Avery Admin");
  await expect(page).toHaveTitle("GTM Launch Studio");
  await expect(page.getByRole("heading", { level: 1, name: "Welcome, Avery Admin" })).toBeVisible();
  await expect(
    page.getByRole("banner").getByRole("link", { name: "GTM Launch Studio home" }),
  ).toBeVisible();
});

test("the frontend reaches the backend through the /api proxy", async ({ page }) => {
  await logInAs(page, "Avery Admin");
  await expect(page.getByText("API: OK")).toBeVisible();
});

// ADR-0008: the theme is an open request the login page makes, and nothing on the page is a broken image
// (the demo catalog has no logo or pictograms, so the shell falls back to plain icons).
test("the theme loads before login and no image is broken", async ({ page }) => {
  const theme = page.waitForResponse((response) => response.url().includes("/api/branding"));
  await page.goto("/login");
  expect((await theme).status()).toBe(200);
  await logInAs(page, "Avery Admin");
  const broken = await page
    .locator("img")
    .evaluateAll((images) =>
      images
        .filter((img) => !(img as unknown as { naturalWidth: number }).naturalWidth)
        .map((img) => img.getAttribute("src")),
    );
  expect(broken).toEqual([]);
});
