import { expect, test, type Page } from "@playwright/test";
import { cellStatus, logInAs, logOut } from "./helpers";

// Review in the app (S38b, ADR-0010) on the e2e backend: the API and the worker, the mock LLM and the demo
// catalog. In the demo catalog the GTM Brief and the Release Digest are approved by the `pmm` role (Priya) only,
// and the Capability Summary by `enablement` (Peyton). The demo catalog's Battlecard is approved by both roles
// alike, so it can't show a person being refused.
//
// Priya drafts a solution in a launch, asks for changes to the GTM Brief, regenerates it and approves the new
// version, and the board and the dashboard follow without a reload: every step after the first page load moves
// by links, so the query cache is the same one the decision has to refresh. Peyton then sees the same launch:
// Approve is disabled on Priya's assets with the roles that can, and enabled on their own.
//
// What the next draft was written with ("Reviewer feedback on the previous version") is not visible from here:
// the worker is its own process with its own mock model. The backend tests check the prompt and that its cached
// prefix is unchanged (tests/service/test_reviews.py and tests/unit/test_prompting.py).

const nav = (page: Page) => page.getByRole("navigation", { name: "Main" });

/** Home's card for the launch, found by the link to it. */
const launchCard = (page: Page, launchName: string) =>
  page.getByRole("listitem").filter({ has: page.getByRole("link", { name: launchName }) });

/** The number in "Waiting for your review: n" on the launch's card. */
async function waiting(page: Page, launchName: string): Promise<number> {
  const line = launchCard(page, launchName).getByText(/^Waiting for your review: \d+$/);
  const text = await line.textContent();
  return Number(/(\d+)$/.exec(text ?? "")?.[1]);
}

test("a reviewer asks for changes, regenerates and approves, and the board and dashboard follow", async ({
  page,
}) => {
  test.setTimeout(180_000);
  const launchName = `E2E review ${Date.now()}`;

  // Priya creates a launch and a solution in it, adds a note and drafts the Tier 3 assets.
  await logInAs(page, "Priya Marketing");
  await page.getByRole("button", { name: "Create launch" }).first().click();
  const create = page.getByRole("dialog", { name: "Create launch" });
  await create.getByRole("textbox", { name: "Name" }).fill(launchName);
  await create.getByRole("button", { name: "Create launch" }).click();
  await page
    .getByRole("dialog", { name: "Launch created" })
    .getByRole("link", { name: "Open launch" })
    .click();
  await page.getByRole("tab", { name: "Solutions" }).click();
  await page.getByRole("button", { name: "Create solution" }).click();
  await page
    .getByRole("dialog", { name: "Create solution" })
    .getByRole("textbox", { name: "Name" })
    .fill("Review solution");
  await page
    .getByRole("dialog", { name: "Create solution" })
    .getByRole("button", { name: "Create solution" })
    .click();
  await expect(page.getByRole("heading", { level: 1, name: "Review solution" })).toBeVisible();

  await page.getByRole("textbox", { name: "Note" }).fill("Beta customers want it before March.");
  await page.getByRole("button", { name: "Add note" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Note added" })).toBeVisible();
  await page.getByRole("tab", { name: "Plan" }).click();
  await page.getByRole("combobox", { name: "Select a tier" }).selectOption({ label: "Tier 3" });
  await page.getByRole("button", { name: "Set tier" }).click();
  await expect(page.getByText("Tier set to Tier 3")).toBeVisible();
  await page.getByRole("button", { name: "Generate drafts" }).click();
  await expect(page.getByText(/^\d+\/\d+ drafts ready$/)).toBeVisible({ timeout: 60_000 });

  // The dashboard says how many drafts wait for Priya.
  await nav(page).getByRole("link", { name: "Home" }).click();
  const before = await waiting(page, launchName);
  expect(before).toBeGreaterThan(0);

  // The board has her drafts ready for review. She opens the GTM Brief from its cell and sees Approve enabled.
  await page.getByRole("link", { name: launchName }).click();
  const board = page.getByRole("table", { name: "Launch board" });
  await expect(page.getByRole("button", { name: `Ready for my review: ${before}` })).toBeVisible();
  await board
    .getByRole("row", { name: /Review solution/ })
    .getByRole("link", { name: cellStatus.ready })
    .first()
    .click();
  await page
    .getByRole("tablist", { name: "Drafts" })
    .getByRole("tab", { name: "GTM Brief" })
    .click();
  const review = page.getByRole("region", { name: "Review" });
  await expect(page.getByRole("note")).toContainText("Draft, not approved");
  await expect(review.getByRole("button", { name: "Approve draft" })).toBeEnabled();

  // A request for changes needs a comment.
  await review.getByRole("button", { name: "Request changes" }).click();
  const dialog = page.getByRole("dialog", { name: "Request changes to GTM Brief?" });
  await expect(dialog.getByRole("button", { name: "Request changes" })).toBeDisabled();
  await dialog.getByRole("textbox", { name: "Comment" }).fill("Name the audience in the opening.");
  await dialog.getByRole("button", { name: "Request changes" }).click();
  await expect(review.getByText("Changes requested", { exact: true }).first()).toBeVisible();
  await expect(page.getByRole("note")).toContainText("Changes requested by Priya Marketing");
  await expect(review.getByRole("button", { name: "Approve draft" })).toHaveCount(0);
  await expect(review.getByRole("list", { name: "Review history" })).toContainText(
    "Name the audience in the opening.",
  );

  // She regenerates: the new version starts again as not approved, and the history keeps the request.
  await page.getByRole("button", { name: "Regenerate draft" }).click();
  await expect(page.getByText("Version 2", { exact: true })).toBeVisible({ timeout: 60_000 });
  await expect(page.getByRole("note")).toContainText("Draft, not approved");
  await expect(review.getByRole("button", { name: "Approve draft" })).toBeEnabled();
  await expect(review.getByRole("list", { name: "Review history" })).toContainText(
    "Requested changes, version 1",
  );

  // She approves it.
  await review.getByRole("button", { name: "Approve draft" }).click();
  await expect(review.getByText("Draft approved")).toBeVisible();
  await expect(page.getByRole("note")).toContainText("Approved by Priya Marketing,");
  await expect(review.getByRole("button", { name: "Reopen approval" })).toBeEnabled();

  // The dashboard's count has one fewer, and the board shows Approved, with no reload in between.
  await nav(page).getByRole("link", { name: "Home" }).click();
  await expect(launchCard(page, launchName)).toContainText(
    `Waiting for your review: ${before - 1}`,
  );
  await expect(
    launchCard(page, launchName).getByRole("list", { name: "Assets by status" }),
  ).toContainText("Approved: 1");
  await page.getByRole("link", { name: launchName }).click();
  await expect(
    board
      .getByRole("row", { name: /Review solution/ })
      .getByRole("link", { name: cellStatus.approved }),
  ).toHaveCount(1);
  await logOut(page, "Priya Marketing");

  // Peyton holds the `enablement` role. They see the same launch: Priya's assets are not theirs to approve, their own are.
  await logInAs(page, "Peyton Enablement");
  await page.getByRole("link", { name: launchName }).click();
  await board
    .getByRole("row", { name: /Review solution/ })
    .getByRole("link", { name: cellStatus.ready })
    .first()
    .click();
  const drafts = page.getByRole("tablist", { name: "Drafts" });
  await drafts.getByRole("tab", { name: "Release Digest" }).click();
  const refused = review.getByRole("button", { name: "Approve draft" });
  await expect(refused).toBeDisabled();
  await expect(refused).toHaveAccessibleDescription(
    "Only Product marketing can approve this asset.",
  );
  await expect(review.getByRole("button", { name: "Request changes" })).toBeDisabled();

  await drafts.getByRole("tab", { name: "Capability Summary" }).click();
  await expect(review.getByRole("button", { name: "Approve draft" })).toBeEnabled();
  await review.getByRole("button", { name: "Approve draft" }).click();
  await expect(page.getByRole("note")).toContainText("Approved by Peyton Enablement,");
});
