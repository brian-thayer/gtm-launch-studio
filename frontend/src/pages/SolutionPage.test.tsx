import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse, type HttpHandler } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  adminMe,
  catalogWithDecider,
  draftSummary,
  job,
  launchDetailFixture,
  launchFixture,
  launchSolution,
  meWith,
  noTierPlan,
  noTierSolution,
  planItem,
  recommendationDraft,
  solutionFixture,
  tierPlan,
  viewerMe,
} from "@/test/fixtures";
import {
  catalogHandlers,
  launchHandlers,
  launchWorld,
  sessionHandlers,
  solutionHandlers,
  solutionWorld,
  type Call,
  type SolutionWorld,
} from "@/test/handlers";
import { nodeFile, useNodeFormData } from "@/test/multipart";
import { renderApp } from "@/test/renderApp";
import { server } from "@/test/server";

// The job list is read every 20 ms instead of every 2 s while a job is queued or running.
vi.mock("@/lib/polling", () => ({ JOBS_POLL_MS: 20 }));

const base = `/api/solutions/${solutionFixture.id}`;
const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** Open the solution as `me`. `overrides` go first: MSW answers with the first handler that matches. */
async function openSolution({
  me = adminMe,
  tab,
  asset,
  world = solutionWorld(),
  overrides = [],
}: {
  me?: typeof adminMe;
  tab?: string;
  /** The `?asset=` the Drafts tab opens on, as a link from the launch board has it. */
  asset?: string;
  world?: SolutionWorld;
  overrides?: HttpHandler[];
} = {}) {
  const calls: Call[] = [];
  server.use(
    ...overrides,
    ...sessionHandlers({ me }),
    http.get("*/api/catalog", () => HttpResponse.json(catalogWithDecider)),
    ...catalogHandlers(),
    ...solutionHandlers(world, calls),
  );
  const search = new URLSearchParams({ ...(tab && { tab }), ...(asset && { asset }) }).toString();
  const rendered = renderApp(`/solutions/${world.solution.id}${search ? `?${search}` : ""}`);
  // The first render in a file loads the router and the page, which is slow while other test files run.
  await screen.findByRole("heading", { level: 1, name: world.solution.name }, { timeout: 5000 });
  return { ...rendered, world, calls };
}

const docResult = {
  already_present: false,
  fact_count: 1,
  source: { id: "src-new", kind: "document", label: "plan.md", seq: 3 },
};
const markdown = () => nodeFile("plan.md", "# Plan", "text/markdown");

describe("Context tab", () => {
  // Uploads need Node's own FormData and File (see `multipart.ts`).
  beforeEach(useNodeFormData);
  afterEach(() => vi.unstubAllGlobals());

  it("lists the facts grouped by source, with the fact ID in mono", async () => {
    await openSolution();

    const note = await screen.findByRole("table", { name: "Facts from Kickoff note" });
    expect(
      within(note).getByText("Launches in March for enterprise customers."),
    ).toBeInTheDocument();
    expect(within(note).getByText("F:note.1")).toHaveClass("font-mono");
    const doc = screen.getByRole("table", { name: "Facts from overview.md" });
    expect(within(doc).getByText("F:doc.2.overview")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Widget launch");
    expect(screen.getByText("Tier: Big")).toBeInTheDocument();
  });

  it("shows the shared competitor profile as one group that nobody removes here", async () => {
    const profile = {
      id: "profile",
      kind: "profile",
      label: "Competitor profile",
      seq: 0,
    } as const;
    const world = solutionWorld();
    world.facts.push({
      id: "F:competitor.acme.summary",
      keypath: "competitor.acme.summary",
      label: "Acme: Summary",
      value: "Acme sells widgets.\n\nSource: Analyst report (2026-11-02)",
      version: 0,
      context_key: "facts.audience",
      source: profile,
    });
    await openSolution({ world });

    const table = await screen.findByRole("table", { name: "Facts from Competitor profile" });
    expect(within(table).getByText("F:competitor.acme.summary")).toHaveClass("font-mono");
    expect(
      screen.getByText("Shared by all solutions. Edit it in the catalog."),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Remove document overview.md" })).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Remove competitor profile/ }),
    ).not.toBeInTheDocument();
  });

  it("adds a note and clears the form", async () => {
    const { user, calls } = await openSolution();

    await user.type(await screen.findByRole("textbox", { name: "Title" }), "Pricing");
    await user.type(screen.getByRole("textbox", { name: "Note" }), "Price rises in April.");
    await user.click(screen.getByRole("button", { name: "Add note" }));

    expect(await screen.findByText("Note added")).toBeInTheDocument();
    expect(calls).toContainEqual({
      method: "POST",
      path: `${base}/notes`,
      body: { text: "Price rises in April.", title: "Pricing" },
    });
    expect(screen.getByRole("textbox", { name: "Note" })).toHaveValue("");
  });

  it("uploads a document, showing progress while it runs", async () => {
    let release!: () => void;
    const gate = new Promise<void>((resolve) => (release = resolve));
    let contentType: string | null = null;
    const { user } = await openSolution({
      overrides: [
        http.post("*/api/solutions/:id/documents", async ({ request }) => {
          contentType = request.headers.get("content-type");
          await gate;
          return HttpResponse.json(docResult, { status: 201 });
        }),
      ],
    });

    await user.upload(await screen.findByLabelText("Select a document"), markdown());
    await user.click(screen.getByRole("button", { name: "Upload document" }));

    expect(await screen.findByRole("button", { name: "Uploading file..." })).toBeDisabled();
    release();
    expect(await screen.findByText("Document added")).toBeInTheDocument();
    expect(contentType).toMatch(/^multipart\/form-data; boundary=/);
  });

  it("says when the same document is already in the solution", async () => {
    const { user } = await openSolution({
      overrides: [
        http.post("*/api/solutions/:id/documents", () =>
          HttpResponse.json({ ...docResult, already_present: true }),
        ),
      ],
    });

    await user.upload(await screen.findByLabelText("Select a document"), markdown());
    await user.click(screen.getByRole("button", { name: "Upload document" }));

    expect(await screen.findByText("This document is already in the solution")).toBeInTheDocument();
  });

  it.each([
    [
      "gives the API's reason, as the backend words it",
      HttpResponse.json({ detail: "the file is larger than 10 MB" }, { status: 413 }),
      "Could not upload file. The file is larger than 10 MB.",
    ],
    [
      "falls back to a generic message for anything else",
      HttpResponse.json({ detail: [{ type: "missing", loc: ["body", "file"] }] }, { status: 422 }),
      "Could not upload file. Try again.",
    ],
  ])("when the upload fails, it %s", async (_, response, message) => {
    const { user } = await openSolution({
      overrides: [http.post("*/api/solutions/:id/documents", () => response)],
    });

    await user.upload(await screen.findByLabelText("Select a document"), markdown());
    await user.click(screen.getByRole("button", { name: "Upload document" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(message);
  });

  it("removes a source only after the confirmation", async () => {
    const { user, calls } = await openSolution();
    const remove = await screen.findByRole("button", { name: "Remove document overview.md" });

    // Cancel changes nothing and focus returns to the button that opened the dialog.
    await user.click(remove);
    let dialog = await screen.findByRole("dialog", { name: "Remove document?" });
    expect(within(dialog).getByText(/Its facts leave the solution's context/)).toBeInTheDocument();
    await waitFor(() =>
      expect(within(dialog).getByRole("button", { name: "Cancel" })).toHaveFocus(),
    );
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(remove).toHaveFocus());
    expect(calls.filter((call) => call.method === "DELETE")).toHaveLength(0);

    await user.click(remove);
    dialog = await screen.findByRole("dialog", { name: "Remove document?" });
    await user.click(within(dialog).getByRole("button", { name: "Remove document" }));

    await waitFor(() =>
      expect(
        screen.queryByRole("table", { name: "Facts from overview.md" }),
      ).not.toBeInTheDocument(),
    );
    expect(calls).toContainEqual({
      method: "DELETE",
      path: `${base}/sources/src-doc`,
      body: undefined,
    });
    expect(screen.getByRole("table", { name: "Facts from Kickoff note" })).toBeInTheDocument();
    // The row and the dialog are gone, so the result is said in a status message.
    expect(await screen.findByRole("status", { name: "" })).toHaveTextContent("Document removed");
  });

  it("offers a way in when there is no context yet", async () => {
    await openSolution({ world: solutionWorld({ facts: [] }) });
    expect(await screen.findByRole("heading", { name: "No context yet" })).toBeInTheDocument();
  });
});

describe("Plan tab", () => {
  it("with no tier, plans only the asset that recommends one and blocks Generate", async () => {
    await openSolution({
      tab: "plan",
      world: solutionWorld({ solution: noTierSolution, plan: noTierPlan }),
    });

    const table = await screen.findByRole("table", { name: "Planned assets" });
    expect(within(table).getAllByRole("row")).toHaveLength(2);
    expect(within(table).getByText("Classify")).toBeInTheDocument();
    expect(screen.getByText("No tier set")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Generate drafts" })).toBeDisabled();
    expect(screen.getByText("Set a tier to plan drafts.")).toBeInTheDocument();
  });

  it("with a tier, shows each asset's state as text and enables Generate", async () => {
    await openSolution({ tab: "plan" });

    const table = await screen.findByRole("table", { name: "Planned assets" });
    const rows = within(table).getAllByRole("row");
    expect(within(rows[1]!).getByText("Brief")).toBeInTheDocument();
    expect(within(rows[1]!).getByText("Foundation")).toBeInTheDocument();
    expect(within(rows[1]!).getByText("Ready to draft")).toBeInTheDocument();
    expect(within(rows[3]!).getByText("Not defined yet")).toBeInTheDocument();
    expect(within(rows[4]!).getByText("Not supported yet")).toBeInTheDocument();
    expect(screen.getByText("Also available later: Setup guide")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Generate drafts" })).toBeEnabled();
  });

  it("says why a triggered asset is planned", async () => {
    const plan = {
      ...tierPlan,
      items: [
        ...tierPlan.items,
        {
          ...planItem("battlecard", "Battlecard", "plannable"),
          origin: "trigger" as const,
          reason: "Planned because: Customer conversations change",
        },
      ],
    };
    await openSolution({ tab: "plan", world: solutionWorld({ plan }) });

    const table = await screen.findByRole("table", { name: "Planned assets" });
    const row = within(table).getByRole("row", { name: /Battlecard/ });
    expect(
      within(row).getByText("Planned because: Customer conversations change"),
    ).toBeInTheDocument();
    // A core asset has no reason line.
    expect(within(table).queryByText(/Planned because.*Brief/)).not.toBeInTheDocument();
  });

  it("includes an optional asset only when asked, and starts no drafts", async () => {
    const { user, calls } = await openSolution({ tab: "plan" });

    const include = await screen.findByRole("switch", { name: "Include Extra note" });
    expect(include).not.toBeChecked();
    expect(screen.getByText("Optional for this tier")).toBeInTheDocument();
    expect(
      screen.getByText(
        "An optional asset is planned only when you include it. Including one does not start any drafts.",
      ),
    ).toBeInTheDocument();

    await user.click(include);

    const table = await screen.findByRole("table", { name: "Planned assets" });
    const row = await within(table).findByRole("row", { name: /Extra note/ });
    expect(
      within(row).getByText("Planned because: included for this solution"),
    ).toBeInTheDocument();
    expect(await screen.findByText("Extra note included")).toBeInTheDocument();
    expect(screen.getByRole("switch", { name: "Include Extra note" })).toBeChecked();
    expect(calls.filter((call) => call.method === "PUT")).toEqual([
      { method: "PUT", path: `${base}/optional-assets/extra_note`, body: { opted_in: true } },
    ]);
    expect(calls.filter((call) => call.path.endsWith("/generate"))).toEqual([]);

    await user.click(screen.getByRole("switch", { name: "Include Extra note" }));

    expect(await screen.findByText("Extra note removed from the plan")).toBeInTheDocument();
    expect(within(table).queryByRole("row", { name: /Extra note/ })).not.toBeInTheDocument();
    expect(screen.getByRole("switch", { name: "Include Extra note" })).not.toBeChecked();
    expect(calls.filter((call) => call.method === "PUT").map((call) => call.body)).toEqual([
      { opted_in: true },
      { opted_in: false },
    ]);
  });

  it("gives the API's reason when including an optional asset is refused", async () => {
    const { user } = await openSolution({
      tab: "plan",
      overrides: [
        http.put("*/api/solutions/:id/optional-assets/:assetKey", () =>
          HttpResponse.json(
            { detail: "that asset is not optional for this solution's tier" },
            { status: 422 },
          ),
        ),
      ],
    });

    await user.click(await screen.findByRole("switch", { name: "Include Extra note" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not change optional assets. That asset is not optional for this solution's tier.",
    );
    expect(screen.getByRole("switch", { name: "Include Extra note" })).not.toBeChecked();
  });

  it("sets the tier only when asked, from the catalog's tiers", async () => {
    const { user, calls } = await openSolution({ tab: "plan" });
    const select = await screen.findByRole("combobox", { name: "Select a tier" });

    expect(
      within(select)
        .getAllByRole("option")
        .map((option) => option.textContent),
    ).toEqual(["(None)", "Big", "Small"]);
    expect(calls.filter((call) => call.method === "PUT")).toHaveLength(0);
    expect(screen.getByRole("button", { name: "Set tier" })).toBeDisabled();

    await user.selectOptions(select, "Small");
    await user.click(screen.getByRole("button", { name: "Set tier" }));

    expect(await screen.findByText("Tier set to Small")).toBeInTheDocument();
    expect(calls).toContainEqual({
      method: "PUT",
      path: `${base}/tier`,
      body: { tier_key: "tier_small" },
    });
    expect(await screen.findByText("Tier: Small")).toBeInTheDocument();
  });

  it("queues only the tier decider on Recommend a tier, then offers the recommended tier", async () => {
    const world = solutionWorld({ solution: noTierSolution, plan: noTierPlan });
    const { user, calls, queryClient } = await openSolution({ tab: "plan", world });

    await user.click(await screen.findByRole("button", { name: "Recommend a tier" }));
    await waitFor(() =>
      expect(calls).toContainEqual({
        method: "POST",
        path: `${base}/generate`,
        body: { asset_keys: ["classify"], regenerate: false },
      }),
    );

    // Once the draft exists, the recommendation shows as a chip. Nothing is applied until "Use".
    world.assets = [recommendationDraft];
    await queryClient.invalidateQueries({ queryKey: ["solutions"] });
    expect(await screen.findByText("Recommended: Small")).toBeInTheDocument();
    expect(screen.getByText("A small launch for existing customers.")).toBeInTheDocument();
    expect(calls.filter((call) => call.method === "PUT")).toHaveLength(0);

    await user.click(screen.getByRole("button", { name: "Use Small" }));
    await waitFor(() =>
      expect(calls).toContainEqual({
        method: "PUT",
        path: `${base}/tier`,
        body: { tier_key: "tier_small" },
      }),
    );
  });

  it("generates, follows the jobs until they are done, then stops polling", async () => {
    const frames = [
      [job("brief", "queued"), job("classify", "queued")],
      [job("brief", "succeeded"), job("classify", "running")],
      [job("brief", "succeeded"), job("classify", "succeeded")],
    ];
    let frame = -1;
    let reads = 0;
    let sent: unknown;
    const world = solutionWorld();
    const { user } = await openSolution({
      tab: "plan",
      world,
      overrides: [
        http.get("*/api/solutions/:id/jobs", () => {
          reads += 1;
          return HttpResponse.json(frame < 0 ? [] : frames[frame]);
        }),
        http.post("*/api/solutions/:id/generate", async ({ request }) => {
          sent = await request.json();
          frame = 0;
          return HttpResponse.json({ jobs: frames[0] }, { status: 202 });
        }),
      ],
    });

    await user.click(await screen.findByRole("button", { name: "Generate drafts" }));
    expect(sent).toEqual({ asset_keys: null, regenerate: false });
    const status = await screen.findByText("Generating drafts... 0/2 ready");
    expect(status).toHaveAttribute("role", "status");
    expect(screen.getByRole("button", { name: "Generating drafts..." })).toBeDisabled();
    expect(screen.getAllByText("Queued")).toHaveLength(2);

    frame = 1;
    expect(await screen.findByText("Generating drafts... 1/2 ready")).toBeInTheDocument();
    expect(screen.getByText("Running")).toBeInTheDocument();

    // The last job finishing is when the drafts exist, so the draft list is read again.
    world.assets = [recommendationDraft];
    frame = 2;
    expect(await screen.findByText("2/2 drafts ready")).toBeInTheDocument();
    expect(await screen.findByText("Recommended: Small")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Generate drafts" })).toBeEnabled();

    // Nothing is queued or running, so the polling has stopped.
    await pause(100);
    const settled = reads;
    await pause(150);
    expect(reads).toBe(settled);
  });

  it("shows a failed job's error and retries just that draft", async () => {
    const world = solutionWorld({
      jobs: [
        job("brief", "failed", { error: "the model call failed: refusal" }),
        job("classify", "succeeded"),
      ],
    });
    const { user, calls } = await openSolution({ tab: "plan", world });

    expect(
      await screen.findByText("Could not write the draft. The model call failed: refusal."),
    ).toBeInTheDocument();
    expect(screen.getByText("1/2 drafts ready, 1 failed")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Retry draft for Brief" }));

    await waitFor(() =>
      expect(calls).toContainEqual({
        method: "POST",
        path: `${base}/generate`,
        body: { asset_keys: ["brief"], regenerate: true },
      }),
    );
  });

  it("gives the API's reason when Generate is refused", async () => {
    const { user } = await openSolution({
      tab: "plan",
      overrides: [
        http.post("*/api/solutions/:id/generate", () =>
          HttpResponse.json(
            { detail: "none of this tier's assets can be drafted yet" },
            { status: 409 },
          ),
        ),
      ],
    });
    await user.click(await screen.findByRole("button", { name: "Generate drafts" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not generate drafts. None of this tier's assets can be drafted yet.",
    );
  });

  it("says so when every planned asset already has a draft and the API queues nothing", async () => {
    const { user } = await openSolution({
      tab: "plan",
      overrides: [
        http.post("*/api/solutions/:id/generate", () =>
          HttpResponse.json({ jobs: [] }, { status: 202 }),
        ),
      ],
    });
    await user.click(await screen.findByRole("button", { name: "Generate drafts" }));

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Every asset in this plan that can be drafted already has a draft. To write one again, open it in the Drafts tab and select Regenerate draft.",
    );
    expect(screen.getByRole("button", { name: "Generate drafts" })).toBeEnabled();
    expect(screen.getByText(/for the assets that have none yet/)).toBeInTheDocument();
  });

  it("stops saying nothing is new once the plan changes", async () => {
    const { user } = await openSolution({
      tab: "plan",
      overrides: [
        http.post("*/api/solutions/:id/generate", () =>
          HttpResponse.json({ jobs: [] }, { status: 202 }),
        ),
      ],
    });
    await user.click(await screen.findByRole("button", { name: "Generate drafts" }));
    expect(await screen.findByRole("status")).toHaveTextContent("already has a draft");

    // Including an optional asset adds an asset with no draft, so the line is no longer true.
    await user.click(await screen.findByRole("switch", { name: "Include Extra note" }));
    expect(await screen.findByText("Extra note included")).toBeInTheDocument();

    expect(screen.queryByText(/already has a draft/)).not.toBeInTheDocument();
  });

  it("stops saying nothing is new when the next request does queue a draft", async () => {
    let asked = 0;
    const { user } = await openSolution({
      tab: "plan",
      overrides: [
        http.post("*/api/solutions/:id/generate", async () => {
          asked += 1;
          // The first answer queues nothing, the second queues one draft.
          return HttpResponse.json(
            { jobs: asked === 1 ? [] : [job("brief", "queued")] },
            { status: 202 },
          );
        }),
      ],
    });
    const generate = await screen.findByRole("button", { name: "Generate drafts" });
    await user.click(generate);
    expect(await screen.findByRole("status")).toHaveTextContent("already has a draft");

    await user.click(screen.getByRole("button", { name: "Generate drafts" }));

    await waitFor(() => expect(asked).toBe(2));
    expect(screen.getByRole("status")).not.toHaveTextContent("already has a draft");
  });

  it("reads the drafts again when a job was already done the first time it was read", async () => {
    let posted = false;
    let assetReads = 0;
    const { user } = await openSolution({
      tab: "plan",
      world: solutionWorld({ solution: noTierSolution, plan: noTierPlan }),
      overrides: [
        http.post("*/api/solutions/:id/generate", () => {
          posted = true;
          return HttpResponse.json({ jobs: [] }, { status: 202 });
        }),
        http.get("*/api/solutions/:id/jobs", () =>
          HttpResponse.json(posted ? [job("classify", "succeeded")] : []),
        ),
        // The first read after Generate is too early to see the draft: a later read has to find it.
        http.get("*/api/solutions/:id/assets", () =>
          HttpResponse.json(posted && assetReads++ > 0 ? [recommendationDraft] : []),
        ),
      ],
    });

    await user.click(await screen.findByRole("button", { name: "Recommend a tier" }));
    expect(await screen.findByText("Recommended: Small")).toBeInTheDocument();
  });
});

describe("Drafts tab", () => {
  it("opens each draft in its own tab, labelled as not approved", async () => {
    const world = solutionWorld({
      assets: [
        draftSummary("brief", "Brief", {
          freshness: { stale: true, severity: "minor", changed_count: 1 },
        }),
        draftSummary("classify", "Classify"),
      ],
    });
    await openSolution({ tab: "drafts", world });

    const tabs = await screen.findByRole("tablist", { name: "Drafts" });
    expect(
      within(tabs)
        .getAllByRole("tab")
        .map((tab) => tab.textContent),
    ).toEqual(["Brief (Needs update · Minor)", "Classify"]);
    const draft = await screen.findByRole("article", { name: "Brief" });
    expect(screen.getByRole("note")).toHaveTextContent("Draft, not approved");
    expect(within(draft).getByText("Version 1")).toBeInTheDocument();
    // The header badge and the freshness panel's status line both say it.
    await waitFor(() => expect(within(draft).getAllByText("Needs update · Minor")).toHaveLength(2));
  });

  it("opens the draft the URL names, and keeps the pick in the URL", async () => {
    const world = solutionWorld({
      assets: [draftSummary("brief", "Brief"), draftSummary("classify", "Classify")],
    });
    const { user, router } = await openSolution({ tab: "drafts", asset: "classify", world });

    expect(await screen.findByRole("tab", { name: "Classify", selected: true })).toBeVisible();
    expect(await screen.findByRole("article", { name: "Classify" })).toBeVisible();

    await user.click(screen.getByRole("tab", { name: "Brief" }));
    await waitFor(() =>
      expect(router.state.location.search).toEqual({ tab: "drafts", asset: "brief" }),
    );
    expect(await screen.findByRole("article", { name: "Brief" })).toBeVisible();
  });

  it("opens the first draft when the asset the URL names has none yet", async () => {
    const world = solutionWorld({
      assets: [draftSummary("brief", "Brief"), draftSummary("classify", "Classify")],
    });
    await openSolution({ tab: "drafts", asset: "webinar", world });

    expect(await screen.findByRole("tab", { name: "Brief", selected: true })).toBeVisible();
  });

  it("points an empty list to the Plan tab", async () => {
    const { user } = await openSolution({ tab: "drafts" });
    expect(await screen.findByRole("heading", { name: "No drafts yet" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Open plan" }));
    expect(await screen.findByRole("tab", { name: "Plan", selected: true })).toBeInTheDocument();
  });

  it("offers the asset pack as two downloads, with the drafts counted by status", async () => {
    const world = solutionWorld({
      assets: [draftSummary("brief", "Brief"), draftSummary("classify", "Classify")],
    });
    await openSolution({ tab: "drafts", world });

    const pack = await screen.findByRole("region", { name: "Asset pack" });
    expect(within(pack).getByText(/^2 drafts/)).toBeInTheDocument();
    // S46b: each file in the pack is the asset's own main format, and the other pack adds the rest.
    expect(within(pack).getByText(/Each file is the asset's main format/)).toBeInTheDocument();
    const statuses = within(pack).getByRole("list", { name: "Drafts by status" });
    expect(within(statuses).getByText("Draft, not approved: 2")).toBeInTheDocument();
    const main = within(pack).getByRole("link", { name: "Download pack" });
    expect(main).toHaveAttribute("href", `${base}/pack?formats=primary`);
    expect(main).toHaveAttribute("download");
    expect(within(pack).getByRole("link", { name: "Download pack, all formats" })).toHaveAttribute(
      "href",
      `${base}/pack?formats=all`,
    );
    expect(within(pack).queryByText("Not in the pack")).not.toBeInTheDocument();
  });

  it("lists what the pack leaves out and why", async () => {
    const world = solutionWorld({
      assets: [draftSummary("brief", "Brief")],
      pack: {
        solution_id: solutionFixture.id,
        drafts: 1,
        by_status: [{ status: "draft_not_approved", label: "Draft, not approved", count: 1 }],
        missing: [
          {
            asset_key: "battlecard",
            name: "Battlecard",
            audience: "internal",
            gate: "g1",
            reason: "not drafted yet",
          },
          {
            asset_key: "webinar",
            name: "webinar",
            audience: null,
            gate: null,
            reason: "no asset type is defined for it yet",
          },
        ],
      },
    });
    await openSolution({ tab: "drafts", world });

    const pack = await screen.findByRole("region", { name: "Asset pack" });
    expect(within(pack).getByText(/^1 draft,/)).toBeInTheDocument();
    expect(within(pack).getByRole("heading", { name: "Not in the pack" })).toBeInTheDocument();
    expect(within(pack).getByText("Battlecard: not drafted yet")).toBeInTheDocument();
    expect(
      within(pack).getByText("webinar: no asset type is defined for it yet"),
    ).toBeInTheDocument();
  });

  it("shows no pack before there is a draft", async () => {
    await openSolution({ tab: "drafts" });

    expect(await screen.findByRole("heading", { name: "No drafts yet" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Asset pack" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Download pack/ })).not.toBeInTheDocument();
  });

  it("says so when the pack summary cannot be read, and keeps the drafts", async () => {
    const world = solutionWorld({ assets: [draftSummary("brief", "Brief")] });
    await openSolution({
      tab: "drafts",
      world,
      overrides: [
        http.get(`*${base}/pack/summary`, () =>
          HttpResponse.json({ detail: "x" }, { status: 500 }),
        ),
      ],
    });

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not load asset pack. Try again.",
    );
    expect(await screen.findByRole("article", { name: "Brief" })).toBeInTheDocument();
  });

  it("keeps approval in the draft viewer, and says nothing is approved until it is", async () => {
    const world = solutionWorld({ assets: [recommendationDraft, draftSummary("brief", "Brief")] });
    const { user } = await openSolution({ world });

    // Context and Plan have nothing to review: no control and no word about approval.
    for (const tab of ["Context", "Plan"]) {
      await user.click(await screen.findByRole("tab", { name: tab }));
      await screen.findByRole("tab", { name: tab, selected: true });
      expect(screen.getByRole("main").textContent ?? "").not.toMatch(/approv/i);
      expect(
        screen.queryByRole("button", { name: /approv|reject|publish|reopen/i }),
      ).not.toBeInTheDocument();
    }

    // Drafts: the review panel is the one place with the controls. These drafts are not approved, so the word
    // "approved" appears only in their status, "Draft, not approved".
    await user.click(await screen.findByRole("tab", { name: "Drafts" }));
    await screen.findByRole("note");
    const panel = await screen.findByRole("region", { name: "Review" });
    expect(within(panel).getByRole("button", { name: "Approve draft" })).toBeInTheDocument();
    const text = screen.getByRole("main").textContent ?? "";
    expect(text.replaceAll("Draft, not approved", "")).not.toMatch(/approved/i);
    expect(screen.queryByRole("button", { name: /publish|reject/i })).not.toBeInTheDocument();
  });
});

describe("tabs", () => {
  it("keeps the open tab in the URL and opens it from there", async () => {
    const { user, router } = await openSolution({ tab: "plan" });
    expect(await screen.findByRole("tab", { name: "Plan", selected: true })).toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: "Drafts" }));
    await waitFor(() => expect(router.state.location.search).toEqual({ tab: "drafts" }));
  });

  it("opens on Context for an unknown tab, and tabs work from the keyboard", async () => {
    const { user, router } = await openSolution({ tab: "nonsense" });
    const context = await screen.findByRole("tab", { name: "Context", selected: true });
    expect(screen.getByRole("tablist")).toBeInTheDocument();

    context.focus();
    await user.keyboard("{ArrowRight}");
    expect(await screen.findByRole("tab", { name: "Plan", selected: true })).toHaveFocus();
    expect(router.state.location.search).toEqual({ tab: "plan" });
  });

  it("says when the solution doesn't exist", async () => {
    server.use(
      http.get("*/api/solutions/:id", () =>
        HttpResponse.json({ detail: "no such solution" }, { status: 404 }),
      ),
      ...sessionHandlers({ me: adminMe }),
    );
    renderApp("/solutions/missing");
    expect(await screen.findByRole("heading", { name: "Solution not found" })).toBeInTheDocument();
  });
});

describe("permissions", () => {
  it("lets a reader read everything and disables every control with an explanation", async () => {
    const world = solutionWorld({
      jobs: [job("brief", "failed", { error: "failed" })],
      assets: [draftSummary("brief", "Brief")],
    });
    const { user } = await openSolution({ me: viewerMe, world });

    // Context: readable, nothing writable.
    expect(
      await screen.findByRole("table", { name: "Facts from Kickoff note" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/You can read this solution but not change it/)).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Note" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Add note" })).toBeDisabled();
    expect(screen.getByLabelText("Select a document")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Remove document overview.md" })).toBeDisabled();

    // Plan: the plan is readable, the tier and Generate are not.
    await user.click(screen.getByRole("tab", { name: "Plan" }));
    expect(await screen.findByRole("table", { name: "Planned assets" })).toBeInTheDocument();
    expect(
      screen.getByText(
        /You can read this plan but not change the tier, include optional assets or generate drafts/,
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Select a tier" })).toBeDisabled();
    const optional = screen.getByRole("switch", { name: "Include Extra note" });
    expect(optional).toBeDisabled();
    expect(optional).toHaveAccessibleDescription(/Optional for this tier/);
    expect(screen.getByRole("button", { name: "Recommend a tier" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Retry draft for Brief" })).toBeDisabled();
    const generate = screen.getByRole("button", { name: "Generate drafts" });
    expect(generate).toBeDisabled();
    expect(screen.getByText("You don't have permission to generate drafts.")).toBeInTheDocument();
    expect(generate).toHaveAccessibleDescription("You don't have permission to generate drafts.");

    // Drafts: readable.
    await user.click(screen.getByRole("tab", { name: "Drafts" }));
    expect(await screen.findByText("Draft, not approved")).toBeInTheDocument();
  });

  it("separates changing context from generating drafts", async () => {
    await openSolution({
      me: meWith("solution:read", "catalog:read", "context:write"),
      tab: "plan",
    });

    expect(await screen.findByRole("combobox", { name: "Select a tier" })).toBeEnabled();
    expect(screen.getByText(/You can read this plan but not generate drafts/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Generate drafts" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Recommend a tier" })).toBeDisabled();
  });
});

describe("Breadcrumb", () => {
  const crumbs = () => screen.getByRole("navigation", { name: "Breadcrumb" });

  it("leads from a solution in a launch back to that launch's board", async () => {
    const world = solutionWorld({ solution: launchSolution });
    const { user, router } = await openSolution({
      world,
      overrides: launchHandlers(launchWorld(), []),
    });

    // "Launches > R1.2027 > Widget launch": the launch's name comes from the launch itself.
    expect(within(crumbs()).getByRole("link", { name: "Launches" })).toHaveAttribute("href", "/");
    const launch = await within(crumbs()).findByRole("link", { name: "R1.2027" });
    expect(launch).toHaveAttribute("href", `/launches/${launchFixture.id}?tab=board`);
    expect(within(crumbs()).getByText("Widget launch")).toHaveAttribute("aria-current", "page");
    expect(within(crumbs()).getAllByRole("listitem")).toHaveLength(3);

    await user.click(launch);
    expect(router.state.location.pathname).toBe(`/launches/${launchFixture.id}`);
    expect(router.state.location.search).toEqual({ tab: "board" });
    expect(await screen.findByRole("tab", { name: "Board", selected: true })).toBeVisible();
  });

  it("shows no launch name, and never another launch's, while the launch loads", async () => {
    let release!: () => void;
    const gate = new Promise<void>((resolve) => (release = resolve));
    const world = solutionWorld({ solution: launchSolution });
    await openSolution({
      world,
      overrides: [
        http.get(`*/api/launches/${launchFixture.id}`, async () => {
          await gate;
          return HttpResponse.json(launchDetailFixture);
        }),
      ],
    });

    // The link is already the right one; only its name waits.
    const waiting = within(crumbs()).getByRole("link", { name: "Launch" });
    expect(waiting).toHaveAttribute("href", `/launches/${launchFixture.id}?tab=board`);
    expect(within(crumbs()).queryByText("R1.2027")).not.toBeInTheDocument();

    release();
    expect(await within(crumbs()).findByRole("link", { name: "R1.2027" })).toBeInTheDocument();
  });

  it("starts from Solutions for a solution that is in no launch, and asks for no launch", async () => {
    const asked: string[] = [];
    await openSolution({
      overrides: [
        http.get("*/api/launches/:id", ({ params }) => {
          asked.push(String(params.id));
          return HttpResponse.json({}, { status: 404 });
        }),
      ],
    });

    expect(within(crumbs()).getByRole("link", { name: "Solutions" })).toHaveAttribute(
      "href",
      "/solutions",
    );
    expect(within(crumbs()).getByText("Widget launch")).toHaveAttribute("aria-current", "page");
    expect(within(crumbs()).queryByRole("link", { name: "Launches" })).not.toBeInTheDocument();
    expect(within(crumbs()).getAllByRole("listitem")).toHaveLength(2);
    expect(asked).toEqual([]);
  });
});

describe("Deliverable in the Plan tab", () => {
  it("lists each planned asset's file, and (None) for one that is not defined yet", async () => {
    await openSolution({ tab: "plan" });

    const table = await screen.findByRole("table", { name: "Planned assets" });
    expect(within(table).getByRole("columnheader", { name: "Deliverable" })).toBeInTheDocument();
    // The cells of a row are Asset, Audience, Deliverable, Status and Draft.
    const brief = within(table).getByRole("row", { name: /Brief/ });
    expect(within(brief).getAllByRole("cell")[2]).toHaveTextContent("Markdown (.md)");
    // Deep dive is "not defined yet": the API names no file for it.
    const deep = within(table).getByRole("row", { name: /Deep dive/ });
    expect(within(deep).getAllByRole("cell")[2]).toHaveTextContent("(None)");
  });
});
