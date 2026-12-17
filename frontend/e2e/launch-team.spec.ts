import { expect, test, type Page } from "@playwright/test";
import {
  cellStatus,
  createUndecidedGroups,
  finishImport,
  logInAs,
  logOut,
  nextStep,
  startImport,
  type ImportFile,
} from "./helpers";

// The team launch story (S46a, ADR-0010, checkpoint L2) on the e2e backend: the API and the worker, the mock LLM
// and the demo catalog. It is the same story `gtm seed demo-launch` sets up (fixtures/demo/aha/aha_launch_v1.xlsx
// and v2), played through the app by several people: two launches and a backlog group in one export, a tier on
// two solutions, drafts, approvals by the people whose roles may give them, and then the same export coming back
// with a small edit, a removed cited fact, a changed reference # and a move.
//
// The files are stamped CSVs of the same shape, not the committed .xlsx, because this run's database may already
// hold the seeded story (e2e adopts a running API, see e2e/backend.mjs), and the same IDs would then match it.
//
// The demo catalog's roles differ from the real catalog's: the GTM Brief is approved by `pmm` (Priya) only and
// the Capability Summary by `enablement` (Peyton). Val is a viewer who is on no team: every launch is open to every
// signed-in person (ADR-0011), so Val reads the launch and can't change it. The mock model cites the first two
// facts of a prompt, which for this file are Capabilities and Competitors, so a change to one of them is a
// change to something every draft cited.

const LOCAL_HOSTS = new Set(["localhost", "127.0.0.1"]);
const HEADER =
  "Solution name,Product launch name,Solution ID,Solution reference #,Solution status,Solution description,Capabilities,Competitors";

type Row = {
  n: number;
  name: string;
  launch: string;
  reference: string;
  capabilities: string;
  competitors: string;
};

function exportFile(name: string, stamp: number, rows: Row[]): ImportFile {
  const line = (r: Row) =>
    [
      r.name,
      r.launch,
      `${stamp}${String(r.n).padStart(6, "0")}`,
      r.reference,
      "Planned",
      `${r.name} for the team launch story.`,
      r.capabilities,
      r.competitors,
    ].join(",");
  return {
    name,
    mimeType: "text/csv",
    buffer: Buffer.from([HEADER, ...rows.map(line)].join("\n")),
  };
}

const nav = (page: Page) => page.getByRole("navigation", { name: "Main" });
const board = (page: Page) => page.getByRole("table", { name: "Launch board" });
const rowOf = (page: Page, name: string) =>
  board(page).getByRole("row", { name: new RegExp(name) });
const freshnessOf = (page: Page) =>
  page.getByRole("region", { name: "What changed since this draft" });

/** Open a launch's board from Home. */
async function openBoard(page: Page, launch: string) {
  await nav(page).getByRole("link", { name: "Home" }).click();
  await page.getByRole("link", { name: launch }).click();
  await expect(board(page)).toBeVisible();
}

/** From the board, open the first cell of this solution's row whose name says `status`, then the asset's tab. */
async function openDraft(page: Page, solution: string, status: RegExp, asset: string) {
  await rowOf(page, solution).getByRole("link", { name: status }).first().click();
  await page.getByRole("tablist", { name: "Drafts" }).getByRole("tab", { name: asset }).click();
}

test("a team takes a launch from an export to approved assets and through a change in Aha!", async ({
  page,
}) => {
  test.setTimeout(420_000);
  const stamp = Date.now();
  const launchA = `E2E Alpha ${stamp}`;
  const launchB = `E2E Bravo ${stamp}`;
  const ref = (n: number, suffix = "") => `E2E-TEAM-${stamp}-${n}${suffix}`;
  const v1: Row[] = [
    {
      n: 1,
      name: "Team one",
      launch: launchA,
      reference: ref(1),
      capabilities: "Setup checklist and progress tracking and invites",
      competitors: "Northwind Tools and Fabrikam Suite",
    },
    {
      n: 2,
      name: "Team two",
      launch: launchA,
      reference: ref(2),
      capabilities: "Weekly schedule and per team reports",
      competitors: "Contoso Cloud",
    },
    {
      n: 3,
      name: "Team three",
      launch: launchA,
      reference: ref(3),
      capabilities: "Live status and incident history",
      competitors: "Northwind Tools",
    },
    {
      n: 4,
      name: "Team four",
      launch: launchB,
      reference: ref(4),
      capabilities: "Multi select and preview of changes",
      competitors: "Fabrikam Suite",
    },
    {
      n: 5,
      name: "Parked idea",
      launch: "Parking lot",
      reference: ref(5),
      capabilities: "Theme switch",
      competitors: "",
    },
  ];
  // The second export: a small edit to a capability (minor), a removed Competitors cell (a cited fact is gone:
  // major), a new reference # on the same Solution ID, and one solution that moves from Bravo to Alpha.
  const v2: Row[] = v1.map((row) => {
    if (row.n === 1) return { ...row, capabilities: `${row.capabilities} too` };
    if (row.n === 2) return { ...row, competitors: "" };
    if (row.n === 3) return { ...row, reference: ref(3, "A") };
    if (row.n === 4) return { ...row, launch: launchA };
    return row;
  });

  // Nothing may leave the machine: any request to another host fails the test.
  const outside: string[] = [];
  await page.context().route(
    (url) => !LOCAL_HOSTS.has(url.hostname),
    (route) => {
      outside.push(route.request().url());
      return route.abort();
    },
  );

  // ---- 1. Priya imports the export and maps its groups: two launches, and the backlog value is skipped. ----
  await logInAs(page, "Priya Marketing");
  await startImport(page, exportFile("e2e-team-v1.csv", stamp, v1));
  await createUndecidedGroups(await nextStep(page, "Match launches"));
  const firstReview = await nextStep(page, "Review solutions");
  // The backlog value `Parking lot` is not a launch: its group is skipped, so its row is not offered.
  await expect(firstReview.getByRole("cell", { name: "Team four", exact: true })).toBeVisible();
  await expect(firstReview.getByText("Parked idea")).toHaveCount(0);
  let result = await finishImport(page, 4);
  await expect(result.getByText("Launches created: 2")).toBeVisible();
  await expect(result.getByText("Solutions created: 4")).toBeVisible();
  await result.getByRole("link", { name: `Open ${launchA}` }).click();
  await expect(page.getByRole("heading", { level: 1, name: launchA })).toBeVisible();

  // She sets Tier 3 on two solutions (only the tier decider's approver role may), then drafts two assets for them.
  await page.getByRole("tab", { name: "Solutions" }).click();
  for (const name of ["Team one", "Team two"]) {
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
  await page.getByRole("checkbox", { name: "Capability Summary" }).check();
  await page.getByRole("button", { name: "Draft missing assets" }).click();
  await page
    .getByRole("dialog", { name: "Draft 4 assets for 2 solutions?" })
    .getByRole("button", { name: "Draft 4 assets" })
    .click();
  await expect(page.getByText("Queued 4 drafts for 2 solutions.")).toBeVisible();
  for (const name of ["Team one", "Team two"]) {
    await expect(rowOf(page, name).getByRole("link", { name: cellStatus.ready })).toHaveCount(2, {
      timeout: 90_000,
    });
  }

  // ---- 2. Priya approves Team one's GTM Brief, which is hers to approve. ----
  await openDraft(page, "Team one", cellStatus.ready, "GTM Brief");
  await page
    .getByRole("region", { name: "Review" })
    .getByRole("button", { name: "Approve draft" })
    .click();
  await expect(page.getByRole("note")).toContainText("Approved by Priya Marketing,");
  await logOut(page, "Priya Marketing");

  // ---- 3. Peyton can't approve the GTM Brief, only the roles named can. They approve the Capability Summary. ----
  await logInAs(page, "Peyton Enablement");
  await openBoard(page, launchA);
  // The board says who approves what, and marks the roles Peyton holds (S46b). The list starts closed (S46d).
  await page.getByText("Who approves what", { exact: true }).click();
  const roles = page.getByRole("list", { name: "Approver roles" });
  await expect(
    roles
      .getByRole("listitem")
      .filter({ has: page.getByRole("list", { name: "Assets Enablement approves" }) }),
  ).toContainText("You");
  await expect(
    page.getByRole("list", { name: "Assets Enablement approves" }).getByText("Capability Summary"),
  ).toBeVisible();
  await openDraft(page, "Team two", cellStatus.ready, "GTM Brief");
  // The draft names the file it produces, and the main download is that file (S46b).
  await expect(page.getByText("Deliverable: Web page (.html)")).toBeVisible();
  await expect(page.getByRole("link", { name: "Download Web page (.html)" })).toBeVisible();
  const trail = page.getByRole("navigation", { name: "Breadcrumb" });
  await expect(trail.getByRole("link", { name: launchA })).toBeVisible();
  const review = page.getByRole("region", { name: "Review" });
  const refused = review.getByRole("button", { name: "Approve draft" });
  await expect(refused).toBeDisabled();
  await expect(refused).toHaveAccessibleDescription(
    "Only Product marketing can approve this asset.",
  );
  await page
    .getByRole("tablist", { name: "Drafts" })
    .getByRole("tab", { name: "Capability Summary" })
    .click();
  await expect(review.getByRole("button", { name: "Approve draft" })).toBeEnabled();
  await review.getByRole("button", { name: "Approve draft" }).click();
  await expect(page.getByRole("note")).toContainText("Approved by Peyton Enablement,");
  // The breadcrumb leads back to the launch's board.
  await trail.getByRole("link", { name: launchA }).click();
  await expect(board(page)).toBeVisible();
  await logOut(page, "Peyton Enablement");

  // ---- 4. Val, a viewer on no team, sees the launch and who approved what, and can't change anything. ----
  await logInAs(page, "Val Viewer");
  await expect(page.getByRole("link", { name: launchB })).toBeVisible();
  await openBoard(page, launchA);
  // A viewer holds no approver role, so the list is shown with nothing marked.
  await page.getByText("Who approves what", { exact: true }).click();
  await expect(page.getByRole("list", { name: "Approver roles" })).toBeVisible();
  await expect(page.getByRole("list", { name: "Approver roles" }).getByText("You")).toHaveCount(0);
  await expect(
    rowOf(page, "Team one").getByRole("link", { name: cellStatus.approved }),
  ).toHaveCount(1);
  const draftButton = page.getByRole("button", { name: "Draft missing assets" });
  await expect(draftButton).toBeDisabled();
  await expect(page.getByText("You can read this board but not generate drafts.")).toBeVisible();
  await logOut(page, "Val Viewer");

  // ---- 5. The export comes back. Priya imports it and confirms the one move. ----
  await logInAs(page, "Priya Marketing");
  await startImport(page, exportFile("e2e-team-v2.csv", stamp, v2));
  await nextStep(page, "Match launches");
  const review2 = await nextStep(page, "Review solutions");
  await review2.getByRole("checkbox", { name: /Move to this launch.*Team four/ }).check();
  result = await finishImport(page, 4);
  await expect(result.getByText("Solutions moved: 1")).toBeVisible();
  await result.getByRole("link", { name: `Open ${launchA}` }).click();

  // The Imports tab shows what the import did to the drafts: a minor edit for Team one, a major change for
  // Team two, and nothing for the solution whose reference # changed or the one that moved in.
  await page.getByRole("tab", { name: "Imports" }).click();
  await page.getByRole("button", { name: /^Show changes for e2e-team-v2\.csv/ }).click();
  const report = page.getByRole("list", { name: "Solutions in this import" });
  const impact = async (name: string, drafts: string, fact: string, severity: string) => {
    const solution = report.getByRole("listitem").filter({ hasText: name }).first();
    await expect(solution).toContainText(drafts);
    await solution.getByText(name).first().click();
    const list = solution.getByRole("list", { name: "Drafts that need an update" });
    await expect(list).toContainText("GTM Brief");
    await expect(list).toContainText("Capability Summary");
    await expect(list).toContainText(`Facts this import changed: ${fact}`);
    await expect(list.getByText(severity, { exact: true })).toHaveCount(2);
  };
  await impact("Team one", "2 drafts to update", "Capabilities", "Minor");
  await impact("Team two", "2 drafts to update", "Competitors", "Major");
  for (const name of ["Team three", "Team four"]) {
    await expect(report.getByRole("listitem").filter({ hasText: name }).first()).not.toContainText(
      "drafts to update",
    );
  }

  // The reference # changed on the same solution, and the moved solution is now in Alpha.
  await page.getByRole("tab", { name: "Solutions" }).click();
  await expect(page.getByRole("row", { name: /Team three/ })).toContainText(ref(3, "A"));
  await expect(page.getByRole("row", { name: /Team four/ })).toBeVisible();

  // The board says so in words, and the import queued nothing. Each approval is still there, marked as needing
  // an update: Priya's GTM Brief for Team one (minor) and Peyton's Capability Summary for Team two (major).
  await page.getByRole("tab", { name: "Board" }).click();
  const teamOne = rowOf(page, "Team one");
  const teamTwo = rowOf(page, "Team two");
  await expect(
    teamOne.getByRole("link", { name: cellStatus.approvedNeedsUpdate("minor") }),
  ).toHaveCount(1);
  await expect(teamOne.getByRole("link", { name: cellStatus.needsUpdate("minor") })).toHaveCount(1);
  await expect(
    teamTwo.getByRole("link", { name: cellStatus.approvedNeedsUpdate("major") }),
  ).toHaveCount(1);
  await expect(teamTwo.getByRole("link", { name: cellStatus.needsUpdate("major") })).toHaveCount(1);
  await expect(page.getByText(/^Drafting \d+ assets?\./)).toHaveCount(0);

  // ---- 6. Priya keeps the minor change as it is: the GTM Brief stays approved. ----
  await openDraft(page, "Team one", cellStatus.approvedNeedsUpdate(), "GTM Brief");
  const view = freshnessOf(page);
  await view.getByRole("button", { name: "Keep current draft" }).click();
  const keep = page.getByRole("dialog", { name: "Keep GTM Brief as it is?" });
  await keep
    .getByRole("textbox", { name: "Reason" })
    .fill("A wording change that doesn't touch this brief.");
  await keep.getByRole("button", { name: "Keep current draft" }).click();
  await expect(view.getByText("Draft kept as it is")).toBeVisible();
  await expect(page.getByRole("note")).toContainText("Approved by Priya Marketing,");

  // ---- 7. She updates what changed a lot: the default floor is Moderate and major, so only Team two's drafts. ----
  await openBoard(page, launchA);
  await page.getByRole("button", { name: "Update drafts" }).click();
  const update = page.getByRole("dialog", { name: /^Update 2 drafts for 1 solution/ });
  await expect(update).toBeVisible();
  await update.getByRole("button", { name: "Update 2 drafts" }).click();
  await expect(page.getByText(/^Queued 2 draft updates for 1 solution/)).toBeVisible();

  await expect(teamTwo.getByRole("link", { name: cellStatus.needsUpdate() })).toHaveCount(0, {
    timeout: 90_000,
  });
  await expect(teamTwo.getByRole("link", { name: cellStatus.ready })).toHaveCount(2);
  // Team two's drafts are new versions, so Peyton's approval of the old one doesn't carry over: both wait for a
  // review. Team one's kept approval stands, and its other draft, a minor change below the floor, is left for a
  // person to decide.
  await expect(teamTwo.getByRole("link", { name: cellStatus.approved })).toHaveCount(0);
  await expect(teamOne.getByRole("link", { name: cellStatus.approved })).toHaveCount(1);
  await expect(teamOne.getByRole("link", { name: cellStatus.needsUpdate("minor") })).toHaveCount(1);

  expect(outside).toEqual([]);
});
