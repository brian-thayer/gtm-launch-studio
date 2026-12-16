import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse, type HttpHandler } from "msw";
import { describe, expect, it, vi } from "vitest";
import type { AssetSummary, Me } from "@/api/types";
import { formatDay } from "@/lib/time";
import {
  catalogWithDecider,
  draftSummary,
  job,
  peytonMe,
  priyaMe,
  viewerMe,
} from "@/test/fixtures";
import {
  DECIDED_AT,
  catalogHandlers,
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
const REVIEW_PATH = "/api/asset-versions/version-brief/review";
const priya = { id: priyaMe.id, display_name: priyaMe.display_name };

/** The Brief, as `asset:review` people see it: PMM approves it, and `can_review` says whether `me` is one. */
const brief = (overrides: Partial<AssetSummary> = {}) =>
  draftSummary("brief", "Brief", { approver_roles: [PMM], can_review: true, ...overrides });

/** The Brief already approved by Priya: its version carries the same stamp as the asset. */
function approvedBrief(overrides: Partial<AssetSummary> = {}): AssetSummary {
  const base = brief();
  const stamp = { review_state: "approved", reviewed_by: priya, reviewed_at: DECIDED_AT } as const;
  return { ...base, ...stamp, latest: { ...base.latest, ...stamp }, ...overrides };
}

/** The Drafts tab as `me`, once the first draft's viewer is up. `overrides` go first (MSW: first match wins). */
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
  const panel = await screen.findByRole("region", { name: "Review" });
  return { ...rendered, calls, panel };
}

const reviewCalls = (calls: Call[]) => calls.filter((call) => call.path === REVIEW_PATH);

describe("Review panel: who can decide", () => {
  it("lets the approver approve in one step, and the banner, history and pack follow", async () => {
    const world = solutionWorld({ assets: [brief()] });
    const { user, calls, panel } = await openDrafts(world);

    expect(screen.getByRole("note")).toHaveTextContent("Draft, not approved");
    expect(within(panel).getByText("Ready for review")).toBeInTheDocument();
    const approve = within(panel).getByRole("button", { name: "Approve draft" });
    expect(approve).toBeEnabled();
    expect(within(panel).getByRole("button", { name: "Request changes" })).toBeEnabled();
    expect(await within(panel).findByText("No review decisions yet")).toBeInTheDocument();

    await user.click(approve);

    expect(await within(panel).findByText("Draft approved")).toBeInTheDocument();
    expect(reviewCalls(calls).map((call) => call.body)).toEqual([
      { decision: "approve", comment: null },
    ]);
    await waitFor(() =>
      expect(screen.getByRole("note")).toHaveTextContent(
        `Approved by Priya Marketing, ${formatDay(DECIDED_AT)}`,
      ),
    );
    // An approval is reopened, not repeated.
    expect(await within(panel).findByRole("button", { name: "Reopen approval" })).toBeEnabled();
    expect(within(panel).queryByRole("button", { name: "Approve draft" })).not.toBeInTheDocument();
    const history = await within(panel).findByRole("list", { name: "Review history" });
    expect(history).toHaveTextContent("Approved, version 1");
    expect(history).toHaveTextContent("Priya Marketing (Product marketing)");
    // The pack counts by the API's status, which the decision refreshed.
    const pack = screen.getByRole("region", { name: "Asset pack" });
    expect(await within(pack).findByText("Approved: 1")).toBeInTheDocument();
    expect(within(pack).queryByText(/Draft, not approved/)).not.toBeInTheDocument();
  });

  it("refreshes the draft, the pack, every launch's board and readiness, and Activity after a decision", async () => {
    const world = solutionWorld({ assets: [brief()] });
    const { user, queryClient, panel } = await openDrafts(world);
    const invalidated = vi.spyOn(queryClient, "invalidateQueries");

    await user.click(within(panel).getByRole("button", { name: "Approve draft" }));

    // `["solutions"]` covers the draft, its history and the pack summary. `["launches"]` is the list (the
    // dashboard's count) and each launch's board, so neither needs a reload.
    await waitFor(() => {
      const keys = invalidated.mock.calls.map(([filters]) => filters?.queryKey);
      expect(keys).toContainEqual(["solutions"]);
      expect(keys).toContainEqual(["launches"]);
      expect(keys).toContainEqual(["activity"]);
    });
  });

  it("disables every control for a person without the approver role, and says who can", async () => {
    // Peyton holds another role: the API says `can_review` is false and names the asset's approver roles.
    const world = solutionWorld({ assets: [brief({ can_review: false })] });
    const { calls, panel } = await openDrafts(world, peytonMe);

    const approve = within(panel).getByRole("button", { name: "Approve draft" });
    expect(approve).toBeDisabled();
    expect(approve).toHaveAccessibleDescription(
      "Only Product Marketing (PMM) can approve this asset.",
    );
    const request = within(panel).getByRole("button", { name: "Request changes" });
    expect(request).toBeDisabled();
    expect(request).toHaveAccessibleDescription(
      "Only Product Marketing (PMM) can approve this asset.",
    );
    expect(reviewCalls(calls)).toEqual([]);
  });

  it("names every approver role from the API, however many there are", async () => {
    const roles = [
      PMM,
      { key: "enablement", label: "Enablement" },
      { key: "ops", label: "Operations" },
    ];
    const world = solutionWorld({ assets: [brief({ can_review: false, approver_roles: roles })] });
    const { panel } = await openDrafts(world, peytonMe);

    expect(
      within(panel).getByText(
        "Only Product Marketing (PMM), Enablement, or Operations can approve this asset.",
      ),
    ).toBeInTheDocument();
  });

  it("says who can reopen an approval the person can't reopen", async () => {
    const world = solutionWorld({ assets: [approvedBrief({ can_review: false })] });
    const { panel } = await openDrafts(world, peytonMe);

    const reopen = within(panel).getByRole("button", { name: "Reopen approval" });
    expect(reopen).toBeDisabled();
    expect(reopen).toHaveAccessibleDescription(
      "Only Product Marketing (PMM) can reopen this approval.",
    );
  });

  it("lets a reader read the history and nothing else", async () => {
    const world = solutionWorld({
      assets: [brief({ can_review: false })],
      reviews: {
        brief: [
          {
            version: 1,
            decision: "request_changes",
            comment: "Shorter, please.",
            reviewer: { ...priya, role_labels: ["Product marketing"] },
            at: DECIDED_AT,
          },
        ],
      },
    });
    const { panel } = await openDrafts(world, viewerMe);

    expect(within(panel).getByRole("button", { name: "Approve draft" })).toBeDisabled();
    expect(await within(panel).findByRole("list", { name: "Review history" })).toHaveTextContent(
      "Shorter, please.",
    );
  });

  it("says an asset type the catalog no longer has can't be reviewed", async () => {
    const world = solutionWorld({ assets: [brief({ can_review: false, approver_roles: [] })] });
    const { panel } = await openDrafts(world);

    expect(
      within(panel).getByText(
        "This asset type is no longer in the catalog, so it can't be reviewed.",
      ),
    ).toBeInTheDocument();
    expect(within(panel).getByRole("button", { name: "Approve draft" })).toBeDisabled();
  });

  it("holds the controls while a new draft is being written, even for the approver", async () => {
    const world = solutionWorld({ assets: [brief()], jobs: [job("brief", "running")] });
    const { panel } = await openDrafts(world);

    const approve = within(panel).getByRole("button", { name: "Approve draft" });
    expect(approve).toBeDisabled();
    expect(approve).toHaveAccessibleDescription(
      "A new draft is being written. Review it when it is ready.",
    );
  });
});

describe("Review panel: request changes", () => {
  it("needs a comment, sends it, and shows the state and the comment in the history", async () => {
    const world = solutionWorld({ assets: [brief()] });
    const { user, calls, panel } = await openDrafts(world);

    await user.click(within(panel).getByRole("button", { name: "Request changes" }));
    const dialog = await screen.findByRole("dialog", { name: "Request changes to Brief?" });
    const send = within(dialog).getByRole("button", { name: "Request changes" });
    const comment = within(dialog).getByRole("textbox", { name: "Comment" });

    // Nothing to send yet, and spaces are not a comment.
    expect(send).toBeDisabled();
    await user.type(comment, "   ");
    expect(send).toBeDisabled();
    expect(reviewCalls(calls)).toEqual([]);

    await user.type(comment, "Name the audience in the opening.");
    await user.click(send);

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(reviewCalls(calls).map((call) => call.body)).toEqual([
      { decision: "request_changes", comment: "Name the audience in the opening." },
    ]);
    expect(
      await within(panel).findByText("Changes requested", { selector: "p" }),
    ).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByRole("note")).toHaveTextContent("Changes requested by Priya Marketing"),
    );
    // Nothing to decide until there is a new draft: no controls, and a line that says what is next.
    expect(within(panel).queryByRole("button", { name: "Approve draft" })).not.toBeInTheDocument();
    expect(within(panel).getByText(/Waiting for a new draft/)).toBeInTheDocument();
    expect(await within(panel).findByRole("list", { name: "Review history" })).toHaveTextContent(
      "Name the audience in the opening.",
    );
    // Focus lands on the section, because the button that opened the dialog is gone.
    expect(within(panel).getByRole("heading", { name: "Review" })).toHaveFocus();
  });

  it("cancels without sending anything, and gives focus back to the button", async () => {
    const world = solutionWorld({ assets: [brief()] });
    const { user, calls, panel } = await openDrafts(world);
    const open = within(panel).getByRole("button", { name: "Request changes" });

    await user.click(open);
    const dialog = await screen.findByRole("dialog", { name: "Request changes to Brief?" });
    await user.type(within(dialog).getByRole("textbox", { name: "Comment" }), "Not now");
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(reviewCalls(calls)).toEqual([]);
    expect(open).toHaveFocus();
    // The next visit to the dialog starts empty.
    await user.click(open);
    expect(
      await within(await screen.findByRole("dialog")).findByRole("textbox", { name: "Comment" }),
    ).toHaveValue("");
  });

  it("keeps the dialog and the comment open when the API refuses, and shows its reason there", async () => {
    const world = solutionWorld({ assets: [brief()] });
    const { user, panel } = await openDrafts(world, priyaMe, [
      http.post("*/api/asset-versions/:id/review", () =>
        HttpResponse.json(
          { detail: "a new draft of this asset is being made: wait for it to finish" },
          { status: 409 },
        ),
      ),
    ]);

    await user.click(within(panel).getByRole("button", { name: "Request changes" }));
    const dialog = await screen.findByRole("dialog", { name: "Request changes to Brief?" });
    await user.type(within(dialog).getByRole("textbox", { name: "Comment" }), "Shorter.");
    await user.click(within(dialog).getByRole("button", { name: "Request changes" }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "Could not request changes. A new draft of this asset is being made: wait for it to finish.",
    );
    expect(within(dialog).getByRole("textbox", { name: "Comment" })).toHaveValue("Shorter.");
    // The refusal is shown once, in the dialog.
    expect(screen.getAllByRole("alert")).toHaveLength(1);
  });
});

describe("Review panel: reopen and the states", () => {
  it("reopens an approval with a required comment, and the draft goes back to ready for review", async () => {
    const world = solutionWorld({ assets: [approvedBrief()] });
    const { user, calls, panel } = await openDrafts(world);

    expect(screen.getByRole("note")).toHaveTextContent(
      `Approved by Priya Marketing, ${formatDay(DECIDED_AT)}`,
    );
    await user.click(within(panel).getByRole("button", { name: "Reopen approval" }));
    const dialog = await screen.findByRole("dialog", { name: "Reopen approval of Brief?" });
    const send = within(dialog).getByRole("button", { name: "Reopen approval" });
    expect(send).toBeDisabled();
    await user.type(within(dialog).getByRole("textbox", { name: "Comment" }), "The price changed.");
    await user.click(send);

    expect(await within(panel).findByText("Approval reopened")).toBeInTheDocument();
    expect(reviewCalls(calls).map((call) => call.body)).toEqual([
      { decision: "reopen", comment: "The price changed." },
    ]);
    await waitFor(() => expect(screen.getByRole("note")).toHaveTextContent("Draft, not approved"));
    expect(await within(panel).findByRole("button", { name: "Approve draft" })).toBeEnabled();
  });

  it("shows a refused one-click approval in the page, with the API's reason", async () => {
    const world = solutionWorld({ assets: [brief()] });
    const { user, panel } = await openDrafts(world, priyaMe, [
      http.post("*/api/asset-versions/:id/review", () =>
        HttpResponse.json(
          { detail: "this is not the latest draft of the asset: review the newest one" },
          { status: 409 },
        ),
      ),
    ]);

    await user.click(within(panel).getByRole("button", { name: "Approve draft" }));

    expect(await within(panel).findByRole("alert")).toHaveTextContent(
      "Could not approve draft. This is not the latest draft of the asset: review the newest one.",
    );
    // Nothing changed: still not approved, and the person can try again.
    expect(screen.getByRole("note")).toHaveTextContent("Draft, not approved");
    expect(within(panel).getByRole("button", { name: "Approve draft" })).toBeEnabled();
  });

  it("says a draft that had changes requested is waiting for a new one", async () => {
    const stamp = {
      review_state: "changes_requested",
      reviewed_by: priya,
      reviewed_at: DECIDED_AT,
    } as const;
    const base = brief({ can_review: false });
    const world = solutionWorld({
      assets: [{ ...base, ...stamp, latest: { ...base.latest, ...stamp } }],
    });
    const { panel } = await openDrafts(world);

    expect(screen.getByRole("note")).toHaveTextContent("Changes requested by Priya Marketing");
    expect(
      within(panel).queryByRole("button", { name: /Approve|Reopen|Request/ }),
    ).not.toBeInTheDocument();
    expect(within(panel).getByText(/Waiting for a new draft/)).toBeInTheDocument();
  });

  it("never says approved for a draft that is not", async () => {
    const stamp = {
      review_state: "changes_requested",
      reviewed_by: priya,
      reviewed_at: DECIDED_AT,
    } as const;
    const sentBack = draftSummary("classify", "Classify");
    const world = solutionWorld({
      assets: [brief(), { ...sentBack, ...stamp, latest: { ...sentBack.latest, ...stamp } }],
    });
    const { user } = await openDrafts(world);

    for (const name of ["Brief", "Classify"]) {
      await user.click(screen.getByRole("tab", { name }));
      await screen.findByRole("article", { name });
      // The one place the word may appear is the status "Draft, not approved", and the verb on a button.
      const text = screen.getByRole("main").textContent ?? "";
      expect(text.replaceAll("Draft, not approved", "")).not.toMatch(/approved/i);
      expect(text).not.toMatch(/Approved by/);
    }
  });
});
