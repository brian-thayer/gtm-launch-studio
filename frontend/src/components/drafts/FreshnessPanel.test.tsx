import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse, type HttpHandler } from "msw";
import { describe, expect, it, vi } from "vitest";
import type { AssetSummary, Me } from "@/api/types";
import {
  catalogWithDecider,
  changedFact,
  draftSummary,
  freshnessOf,
  job,
  launchSolution,
  peytonMe,
  priyaMe,
  viewerMe,
} from "@/test/fixtures";
import {
  DECIDED_AT,
  catalogHandlers,
  importHandlers,
  importWorld,
  sessionHandlers,
  solutionHandlers,
  solutionWorld,
  type Call,
  type SolutionWorld,
} from "@/test/handlers";
import { renderApp } from "@/test/renderApp";
import { server } from "@/test/server";

vi.mock("@/lib/polling", () => ({ JOBS_POLL_MS: 20 }));

const PMM = { key: "pmm", label: "Product Marketing (PMM)" };
const VERSION = "version-brief";
const priya = { id: priyaMe.id, display_name: priyaMe.display_name };

/** A Brief that went stale: one cited fact changed, a moderate change. */
const staleBrief = (overrides: Partial<AssetSummary> = {}) =>
  draftSummary("brief", "Brief", {
    approver_roles: [PMM],
    can_review: true,
    freshness: { stale: true, severity: "moderate", changed_count: 1, cited_total: 3 },
    ...overrides,
  });

/** The same Brief already approved by Priya, which a keep must leave approved. */
function approvedStaleBrief(): AssetSummary {
  const base = staleBrief();
  const stamp = { review_state: "approved", reviewed_by: priya, reviewed_at: DECIDED_AT } as const;
  return { ...base, ...stamp, latest: { ...base.latest, ...stamp } };
}

/** A world with the stale Brief and the freshness the API would give it (`can_keep` as the test says). */
function staleWorld(canKeep: boolean, summary: AssetSummary = staleBrief()) {
  return solutionWorld({
    assets: [summary],
    freshness: {
      [VERSION]: freshnessOf(summary, { changed: [changedFact()], can_keep: canKeep }),
    },
  });
}

/** The Drafts tab as `me`, once the freshness panel has loaded. `overrides` go first (MSW: first match wins). */
async function openDrafts(world: SolutionWorld, me: Me = priyaMe, overrides: HttpHandler[] = []) {
  const calls: Call[] = [];
  server.use(
    ...overrides,
    ...sessionHandlers({ me }),
    http.get("*/api/catalog", () => HttpResponse.json(catalogWithDecider)),
    ...catalogHandlers(),
    ...solutionHandlers(world, calls),
  );
  const rendered = renderApp(`/solutions/${world.solution.id}?tab=drafts`);
  await screen.findByRole("heading", { level: 1, name: world.solution.name }, { timeout: 5000 });
  const panel = await screen.findByRole("region", { name: "What changed since this draft" });
  await waitFor(() => expect(within(panel).queryByText("Loading what changed...")).toBeNull());
  return { ...rendered, calls, panel };
}

const callsTo = (calls: Call[], suffix: string) =>
  calls.filter((call) => call.path.endsWith(suffix));

describe("Freshness panel: what changed", () => {
  it("says a draft is up to date, with no actions, and keeps the history", async () => {
    const summary = draftSummary("brief", "Brief", { approver_roles: [PMM] });
    const kept = {
      kind: "keep" as const,
      reason: "The change is only a typo fix.",
      at: DECIDED_AT,
      by: priya,
    };
    const world = solutionWorld({
      assets: [summary],
      freshness: { [VERSION]: freshnessOf(summary, { history: [kept] }) },
    });
    const { panel } = await openDrafts(world);

    expect(within(panel).getByText("Up to date.")).toBeInTheDocument();
    expect(within(panel).queryByRole("button", { name: "Keep current draft" })).toBeNull();
    expect(within(panel).queryByRole("button", { name: "Update draft" })).toBeNull();
    const history = within(panel).getByRole("list", { name: "Keeps and deferrals" });
    expect(history).toHaveTextContent("Kept as it is");
    expect(history).toHaveTextContent("Priya Marketing");
    expect(history).toHaveTextContent("The change is only a typo fix.");
  });

  it("says there is no history yet", async () => {
    const summary = draftSummary("brief", "Brief", { approver_roles: [PMM] });
    const { panel } = await openDrafts(solutionWorld({ assets: [summary] }));

    expect(within(panel).getByText("No keeps or deferrals yet")).toBeInTheDocument();
  });

  it("shows each changed fact old to new, how much, who changed it and through which import", async () => {
    const world = staleBrief();
    const removed = changedFact({
      keypath: "aha.comments",
      label: "Comments",
      kind: "removed",
      old: "Looks good.",
      new: null,
      change_ratio: 0,
    });
    const freshness = freshnessOf(world, {
      severity: "major",
      changed: [changedFact()],
      removed: [removed],
      changed_count: 2,
      cited_total: 3,
    });
    const { panel } = await openDrafts(
      solutionWorld({
        solution: launchSolution,
        assets: [world],
        freshness: { [VERSION]: freshness },
      }),
      priyaMe,
      importHandlers(importWorld()),
    );

    expect(within(panel).getByText(/Needs update · Major/)).toBeInTheDocument();
    expect(panel).toHaveTextContent("Cited facts changed or removed: 2 of 3.");
    const list = within(panel).getByRole("list", { name: "Facts that changed" });
    const [changed, gone] = within(list).getAllByRole("listitem") as [HTMLElement, HTMLElement];

    expect(changed).toHaveTextContent("Changed");
    expect(changed).toHaveTextContent("Description");
    expect(changed).toHaveTextContent("38% of the text changed");
    expect(within(changed).getByText("Old value").nextElementSibling).toHaveTextContent(
      "Reports by email.",
    );
    expect(within(changed).getByText("New value").nextElementSibling).toHaveTextContent(
      "Reports by email, weekly.",
    );
    // The file name comes from the launch's import history.
    await waitFor(() =>
      expect(changed).toHaveTextContent(
        "Changed by Priya Marketing through an Aha! import (aha_launch_mix.xlsx)",
      ),
    );

    // A removed fact has the value it had and no new one.
    expect(gone).toHaveTextContent("Removed");
    expect(gone).toHaveTextContent("Comments");
    expect(within(gone).getByText("Value when drafted").nextElementSibling).toHaveTextContent(
      "Looks good.",
    );
    expect(within(gone).queryByText("New value")).toBeNull();
    expect(gone).toHaveTextContent("Removed by Priya Marketing");
  });

  it("names the import only as an Aha! import when the solution is in no launch", async () => {
    const { panel } = await openDrafts(staleWorld(true));

    const list = within(panel).getByRole("list", { name: "Facts that changed" });
    expect(list).toHaveTextContent("Changed by Priya Marketing through an Aha! import,");
    expect(list).not.toHaveTextContent("aha_launch_mix.xlsx");
  });

  it("lists a new fact the asset asks for, and a tier change", async () => {
    const summary = staleBrief();
    const world = solutionWorld({
      assets: [summary],
      freshness: {
        [VERSION]: freshnessOf(summary, {
          added_required: [
            {
              keypath: "aha.competitors",
              label: "Competitors",
              context_key: "facts.competitors",
              added_by: priya,
              import_id: null,
              at: "2026-12-11T10:30:00Z",
            },
          ],
          tier_changed: true,
        }),
      },
    });
    const { panel } = await openDrafts(world);

    const added = within(panel).getByRole("list", { name: "New facts this asset asks for" });
    expect(added).toHaveTextContent("Competitors is new, and this asset type asks for it");
    expect(added).toHaveTextContent("Added by Priya Marketing");
    // `tier_big` was the tier it was drafted for, and the solution is now at another (the fixtures' labels).
    expect(panel).toHaveTextContent(
      /The tier changed\. This draft was written for .+, and the solution is now at .+\./,
    );
    // Nothing changed or was removed, so no change list.
    expect(within(panel).queryByRole("list", { name: "Facts that changed" })).toBeNull();
  });

  it("says it could not load what changed", async () => {
    const world = staleWorld(true);
    const calls: Call[] = [];
    server.use(
      http.get("*/api/asset-versions/:versionId/freshness", () =>
        HttpResponse.json({ detail: "boom" }, { status: 500 }),
      ),
      ...sessionHandlers({ me: priyaMe }),
      http.get("*/api/catalog", () => HttpResponse.json(catalogWithDecider)),
      ...catalogHandlers(),
      ...solutionHandlers(world, calls),
    );
    renderApp(`/solutions/${world.solution.id}?tab=drafts`);

    const panel = await screen.findByRole("region", { name: "What changed since this draft" });
    expect(await within(panel).findByRole("alert")).toHaveTextContent(
      "Could not load what changed. Try again.",
    );
  });
});

describe("Freshness panel: keep current draft", () => {
  it("keeps the draft as Priya with a reason: it is up to date again and the approval stays", async () => {
    const world = staleWorld(true, approvedStaleBrief());
    const { user, calls, panel } = await openDrafts(world);
    expect(screen.getByRole("note")).toHaveTextContent("Approved by Priya Marketing");

    const open = within(panel).getByRole("button", { name: "Keep current draft" });
    expect(open).toBeEnabled();
    await user.click(open);

    const dialog = await screen.findByRole("dialog", { name: "Keep Brief as it is?" });
    const submit = within(dialog).getByRole("button", { name: "Keep current draft" });
    // The API needs a reason, so the button waits for one.
    expect(submit).toBeDisabled();
    await user.type(within(dialog).getByLabelText(/Reason/), "  Still correct for this launch.  ");
    expect(submit).toBeEnabled();
    await user.click(submit);

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(callsTo(calls, "/keep").map((call) => call.body)).toEqual([
      { reason: "Still correct for this launch." },
    ]);
    expect(await within(panel).findByText("Draft kept as it is")).toBeInTheDocument();
    expect(await within(panel).findByText("Up to date.")).toBeInTheDocument();
    expect(within(panel).queryByRole("button", { name: "Keep current draft" })).toBeNull();
    const history = within(panel).getByRole("list", { name: "Keeps and deferrals" });
    expect(history).toHaveTextContent("Kept as it is");
    expect(history).toHaveTextContent("Still correct for this launch.");
    // The approval is untouched: the banner still says approved.
    expect(screen.getByRole("note")).toHaveTextContent("Approved by Priya Marketing");
    // The button that opened the dialog is gone, so focus goes to the section's heading.
    await waitFor(() =>
      expect(
        within(panel).getByRole("heading", { name: "What changed since this draft" }),
      ).toHaveFocus(),
    );
    // A keep starts no draft.
    expect(callsTo(calls, "/generate")).toEqual([]);
  });

  it("gives focus back to the button when the dialog is cancelled, and sends nothing", async () => {
    const { user, calls, panel } = await openDrafts(staleWorld(true));

    const open = within(panel).getByRole("button", { name: "Keep current draft" });
    await user.click(open);
    const dialog = await screen.findByRole("dialog", { name: "Keep Brief as it is?" });
    await user.type(within(dialog).getByLabelText(/Reason/), "Not sure yet");
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(open).toHaveFocus();
    expect(callsTo(calls, "/keep")).toEqual([]);
    expect(within(panel).queryByText("Draft kept as it is")).toBeNull();
  });

  it("disables Keep for a person without the asset's approver role, and says who can", async () => {
    // Peyton can generate but is not a PMM: the API says `can_keep` is false.
    const { panel } = await openDrafts(staleWorld(false), peytonMe);

    const keep = within(panel).getByRole("button", { name: "Keep current draft" });
    expect(keep).toBeDisabled();
    expect(keep).toHaveAccessibleDescription(
      "Only Product Marketing (PMM) can keep this draft as it is.",
    );
    // Defer and Update need another permission, which Peyton has.
    expect(within(panel).getByRole("button", { name: "Defer update" })).toBeEnabled();
    expect(within(panel).getByRole("button", { name: "Update draft" })).toBeEnabled();
  });

  it("shows the API's refusal in the dialog and keeps it open", async () => {
    // The panel believed the person could keep it (`can_keep`), but the API says no.
    const world = staleWorld(true);
    const { user, panel } = await openDrafts(world, priyaMe, [
      http.post("*/api/asset-versions/:versionId/keep", () =>
        HttpResponse.json(
          { detail: "only product marketing can keep this draft" },
          { status: 403 },
        ),
      ),
    ]);

    await user.click(within(panel).getByRole("button", { name: "Keep current draft" }));
    const dialog = await screen.findByRole("dialog", { name: "Keep Brief as it is?" });
    await user.type(within(dialog).getByLabelText(/Reason/), "Still right");
    await user.click(within(dialog).getByRole("button", { name: "Keep current draft" }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "Could not keep draft. Only product marketing can keep this draft.",
    );
    expect(screen.getByRole("dialog", { name: "Keep Brief as it is?" })).toBeInTheDocument();
    expect(within(panel).queryByText("Draft kept as it is")).toBeNull();
  });

  it("holds Keep while a new draft is being written, even for the approver", async () => {
    const world = staleWorld(true);
    world.jobs = [job("brief", "running")];
    const { panel } = await openDrafts(world);

    const keep = within(panel).getByRole("button", { name: "Keep current draft" });
    expect(keep).toBeDisabled();
    expect(keep).toHaveAccessibleDescription("A new draft is being written.");
  });

  it("says the asset type is gone when the catalog no longer has it", async () => {
    const summary = staleBrief({ approver_roles: [], can_review: false });
    const world = solutionWorld({
      assets: [summary],
      freshness: { [VERSION]: freshnessOf(summary, { changed: [changedFact()], can_keep: false }) },
    });
    const { panel } = await openDrafts(world);

    expect(
      within(panel).getByRole("button", { name: "Keep current draft" }),
    ).toHaveAccessibleDescription(
      "This asset type is no longer in the catalog, so this draft can't be kept.",
    );
  });
});

describe("Freshness panel: defer update", () => {
  it("defers with a reason, and starts nothing", async () => {
    const { user, calls, panel } = await openDrafts(staleWorld(false), peytonMe);

    await user.click(within(panel).getByRole("button", { name: "Defer update" }));
    const dialog = await screen.findByRole("dialog", { name: "Defer the update to Brief?" });
    await user.type(within(dialog).getByLabelText("Reason (optional)"), "After the launch.");
    await user.click(within(dialog).getByRole("button", { name: "Defer update" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(callsTo(calls, "/defer").map((call) => call.body)).toEqual([
      { reason: "After the launch." },
    ]);
    // The status line says it ("Update deferred" is also the history's word, so read the status by its role).
    await waitFor(() =>
      expect(within(panel).getByRole("status")).toHaveTextContent("Update deferred"),
    );
    expect(panel).toHaveTextContent("Needs update · Moderate. Update deferred.");
    expect(within(panel).getByRole("list", { name: "Keeps and deferrals" })).toHaveTextContent(
      "After the launch.",
    );
    // A deferral doesn't repeat, and the draft is still stale, so the other two actions remain.
    expect(within(panel).getByRole("button", { name: "Defer update" })).toBeDisabled();
    expect(within(panel).getByRole("button", { name: "Keep current draft" })).toBeDisabled();
    expect(callsTo(calls, "/generate")).toEqual([]);
    // The header badge reads the same refreshed summary.
    expect(await screen.findAllByText("Update deferred · Moderate")).not.toHaveLength(0);
  });

  it("does not need a reason", async () => {
    const { user, calls, panel } = await openDrafts(staleWorld(false), peytonMe);

    await user.click(within(panel).getByRole("button", { name: "Defer update" }));
    const dialog = await screen.findByRole("dialog", { name: "Defer the update to Brief?" });
    const submit = within(dialog).getByRole("button", { name: "Defer update" });
    expect(submit).toBeEnabled();
    await user.click(submit);

    await waitFor(() => expect(callsTo(calls, "/defer")).toHaveLength(1));
    expect(callsTo(calls, "/defer")[0]?.body).toEqual({ reason: null });
  });

  it("is off for someone who can read but not generate", async () => {
    const { panel } = await openDrafts(staleWorld(false), viewerMe);

    const note =
      "You can read this draft but not defer or update it. Contact your administrator to get access.";
    for (const name of ["Defer update", "Update draft"]) {
      const button = within(panel).getByRole("button", { name });
      expect(button).toBeDisabled();
      expect(button).toHaveAccessibleDescription(note);
    }
  });
});

describe("Freshness panel: update draft", () => {
  it("writes a new version of only this asset, on the person's say-so", async () => {
    const { user, calls, panel } = await openDrafts(staleWorld(true));

    await user.click(within(panel).getByRole("button", { name: "Update draft" }));

    await waitFor(() => expect(callsTo(calls, "/generate")).toHaveLength(1));
    expect(callsTo(calls, "/generate")[0]?.body).toEqual({
      asset_keys: ["brief"],
      regenerate: true,
    });
  });

  it("holds all three buttons while a draft is being written, with one note", async () => {
    const world = staleWorld(true);
    world.jobs = [job("brief", "queued")];
    const { panel } = await openDrafts(world);

    const buttons = ["Keep current draft", "Defer update", "Updating draft..."].map((name) =>
      within(panel).getByRole("button", { name }),
    );
    for (const button of buttons) {
      expect(button).toBeDisabled();
      expect(button).toHaveAccessibleDescription("A new draft is being written.");
    }
    expect(within(panel).getAllByText("A new draft is being written.")).toHaveLength(1);
  });
});
