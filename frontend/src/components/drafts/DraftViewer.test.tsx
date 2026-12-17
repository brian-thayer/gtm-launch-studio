import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  adminMe,
  catalogWithDecider,
  draftDetail,
  draftSummary,
  job,
  meWith,
  recommendationDraft,
  viewerMe,
} from "@/test/fixtures";
import {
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

const brief = draftSummary("brief", "Brief", {
  freshness: { stale: true, severity: "minor", changed_count: 1 },
});

/** Open the solution's Drafts tab as `me` and wait for the first draft's viewer. */
async function openDrafts(world: SolutionWorld, me = adminMe) {
  const calls: Call[] = [];
  server.use(
    ...sessionHandlers({ me }),
    http.get("*/api/catalog", () => HttpResponse.json(catalogWithDecider)),
    ...catalogHandlers(),
    ...solutionHandlers(world, calls),
  );
  const rendered = renderApp(`/solutions/${world.solution.id}?tab=drafts`);
  await screen.findByRole("heading", { level: 1, name: world.solution.name }, { timeout: 5000 });
  await screen.findByRole("note");
  return { ...rendered, calls };
}

/**
 * jsdom saves nothing: record what the page hands to the browser as a download (the file name and the blob
 * URL it clicked on) instead.
 */
function captureDownloads() {
  const saved: { fileName: string; href: string }[] = [];
  Object.assign(URL, { createObjectURL: vi.fn(() => "blob:draft"), revokeObjectURL: vi.fn() });
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    saved.push({ fileName: this.download, href: this.href });
  });
  return saved;
}

const pdfBrief = draftSummary("brief", "Brief", { renderable_formats: ["html", "pdf"] });
const PDF_URL = "*/api/drafts/version-brief/render";

afterEach(() => {
  vi.restoreAllMocks();
  Reflect.deleteProperty(URL, "createObjectURL");
  Reflect.deleteProperty(URL, "revokeObjectURL");
});

describe("Draft viewer", () => {
  it("shows the banner, the draft, its checks, missing inputs and citations", async () => {
    const world = solutionWorld({
      assets: [brief],
      details: {
        brief: draftDetail(brief, {
          rendered_md:
            "# Brief\n\nWidget adds **proactive outreach**.\n\n<script>alert(1)</script>",
          manifest: [
            ["F:doc.2.overview", "h1"],
            ["F:note.1", "h2"],
            ["F:gone.1", "h3"],
          ],
          checks: {
            grounding: {
              ok: false,
              unknown_ids: [
                { fact_id: "F:made.up", path: "claims.0", claim: "Ships to everyone." },
              ],
              uncited_claims: [{ path: "claims.1", claim: "It is the best." }],
            },
            brand: {
              ok: false,
              hard: [
                {
                  rule: "banned_external",
                  matched: "world-class",
                  suggestion: "remove it from an external asset",
                  claim: "A world-class widget.",
                  path: "claims.2",
                },
              ],
              soft: [
                {
                  rule: "avoid",
                  matched: "utilise",
                  suggestion: "use",
                  claim: "Utilise it.",
                  path: "claims.3",
                },
              ],
            },
          },
          missing_inputs: ["Launch date", "Pricing"],
        }),
      },
    });
    await openDrafts(world);

    expect(screen.getByRole("note")).toHaveTextContent("Draft, not approved");
    const draft = screen.getByRole("article", { name: "Brief" });
    expect(within(draft).getByText("Tier: Big")).toBeInTheDocument();
    expect(within(draft).getByText("Version 1")).toBeInTheDocument();
    expect(
      within(draft)
        .getByText(/Last updated/)
        .querySelector("time"),
    ).toHaveAttribute("datetime", brief.latest.created_at);
    // The header badge and the freshness panel's status line both say it.
    await waitFor(() => expect(within(draft).getAllByText("Needs update · Minor")).toHaveLength(2));

    // Markdown through the safe renderer: raw HTML stays text.
    expect(within(draft).getByRole("heading", { name: "Brief", level: 1 })).toBeInTheDocument();
    expect(within(draft).getByText("proactive outreach").tagName).toBe("STRONG");
    expect(document.querySelector("script")).toBeNull();
    expect(within(draft).getByText("<script>alert(1)</script>")).toBeInTheDocument();

    // Checks: counts on the badges, then each finding.
    expect(within(draft).getByText("Grounding: 2 problems")).toBeInTheDocument();
    expect(within(draft).getByText("Brand: 1 hard, 1 soft")).toBeInTheDocument();
    const grounding = within(draft).getByRole("list", { name: "Grounding problems" });
    expect(grounding).toHaveTextContent("Ships to everyone.");
    expect(grounding).toHaveTextContent("Cites no facts: It is the best.");
    const brand = within(draft).getByRole("list", { name: "Brand findings" });
    expect(brand).toHaveTextContent("world-class (hard, not allowed in an external asset)");
    expect(brand).toHaveTextContent("Suggestion: Remove it from an external asset");
    expect(brand).toHaveTextContent("utilise (soft, term to avoid)");

    // Missing inputs.
    const missing = within(draft).getByRole("region", { name: "Missing inputs" });
    expect(
      within(missing)
        .getAllByRole("listitem")
        .map((item) => item.textContent),
    ).toEqual(["Launch date", "Pricing"]);

    // Citations: each ID with its label and value; one gone from the context; one unknown.
    const citations = within(draft).getByRole("region", { name: "Citations" });
    const items = within(citations).getAllByRole("listitem");
    expect(items).toHaveLength(4);
    expect(items[0]).toHaveTextContent("F:doc.2.overview");
    expect(await within(items[0]!).findByText("Overview")).toBeInTheDocument();
    expect(items[0]).toHaveTextContent("Widget adds proactive outreach to every account.");
    expect(items[1]).toHaveTextContent("Kickoff note");
    expect(items[2]).toHaveTextContent("No longer in this solution's context");
    expect(items[3]).toHaveTextContent("F:made.up");
    expect(items[3]).toHaveTextContent(
      "Unknown fact: not in the context this draft was written from",
    );
  });

  it("says when every check passes and nothing is missing", async () => {
    await openDrafts(solutionWorld({ assets: [draftSummary("brief", "Brief")] }));
    const draft = screen.getByRole("article", { name: "Brief" });
    expect(await within(draft).findByText("Grounding: OK")).toBeInTheDocument();
    expect(within(draft).getByText("Brand: OK")).toBeInTheDocument();
    expect(within(draft).getByText("No missing inputs")).toBeInTheDocument();
    expect(within(draft).queryByText("Needs update · Minor")).not.toBeInTheDocument();
  });

  it("shows a deck draft as text with its structure check", async () => {
    await openDrafts(
      solutionWorld({
        assets: [brief],
        details: {
          brief: draftDetail(brief, {
            rendered_md:
              "# Brief\n\n## Slide 1: Agents keep payments out of recordings.\n\n*Layout: title*\n\n> **Speaker notes:** Open with the problem.\n",
            checks: {
              grounding: { ok: true, unknown_ids: [], uncited_claims: [] },
              brand: { ok: true, hard: [], soft: [] },
              structure: {
                ok: false,
                findings: [
                  { rule: "slide_without_message", path: "slides[1].title", claim: "Overview" },
                ],
              },
            },
          }),
        },
      }),
    );
    const draft = screen.getByRole("article", { name: "Brief" });
    expect(
      within(draft).getByRole("heading", {
        name: "Slide 1: Agents keep payments out of recordings.",
        level: 2,
      }),
    ).toBeInTheDocument();
    expect(within(draft).getByText("Structure: 1 problem")).toBeInTheDocument();
    expect(within(draft).getByRole("list", { name: "Structure problems" })).toHaveTextContent(
      "Slide title is a label, not a message: Overview",
    );
  });

  it("shows no structure badge for a draft without a structure check", async () => {
    await openDrafts(solutionWorld({ assets: [draftSummary("brief", "Brief")] }));
    const draft = screen.getByRole("article", { name: "Brief" });
    expect(await within(draft).findByText("Grounding: OK")).toBeInTheDocument();
    expect(within(draft).queryByText(/^Structure:/)).not.toBeInTheDocument();
  });

  it("says a check did not run when the draft has no result for it", async () => {
    await openDrafts(
      solutionWorld({
        assets: [brief],
        details: { brief: draftDetail(brief, { checks: {} }) },
      }),
    );
    expect(await screen.findByText("Grounding: not checked")).toBeInTheDocument();
    expect(screen.getByText("Brand: not checked")).toBeInTheDocument();
  });

  it("shows the new version once the regenerate job has written it", async () => {
    const world = solutionWorld({ assets: [brief], jobs: [job("brief", "succeeded")] });
    const { user } = await openDrafts(world);
    expect(screen.getByText("Version 1")).toBeInTheDocument();

    world.jobs = [job("brief", "queued", { id: "job-brief-2" })];
    await user.click(screen.getByRole("button", { name: "Regenerate draft" }));
    expect(await screen.findByRole("button", { name: "Regenerating draft..." })).toBeDisabled();

    // The worker writes version 2: the job list changes, so the draft list and the open draft are read again.
    const next = {
      ...brief,
      version_count: 2,
      latest: { ...brief.latest, id: "version-2", version: 2 },
    };
    world.assets = [next];
    world.jobs = [
      job("brief", "succeeded", { id: "job-brief-2", asset_version_id: "version-2", version: 2 }),
    ];
    expect(await screen.findByText("Version 2")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Regenerate draft" })).toBeEnabled();
  });

  it("opens each draft in its own tab", async () => {
    const { user } = await openDrafts(
      solutionWorld({ assets: [brief, draftSummary("deep_dive", "Deep dive")] }),
    );
    const tabs = screen.getByRole("tablist", { name: "Drafts" });
    expect(within(tabs).getByRole("tab", { name: /Brief/, selected: true })).toBeInTheDocument();
    expect(
      within(tabs).getByRole("tab", { name: "Brief (Needs update · Minor)" }),
    ).toBeInTheDocument();

    await user.click(within(tabs).getByRole("tab", { name: "Deep dive" }));
    expect(await screen.findByRole("article", { name: "Deep dive" })).toBeInTheDocument();
    expect(screen.queryByRole("article", { name: "Brief" })).not.toBeInTheDocument();
  });

  it("regenerates only this draft, explicitly, and shows it is being written", async () => {
    const world = solutionWorld({ assets: [brief] });
    const { user, calls } = await openDrafts(world);

    world.jobs = [job("brief", "queued")];
    await user.click(screen.getByRole("button", { name: "Regenerate draft" }));

    await waitFor(() =>
      expect(calls.filter((call) => call.path.endsWith("/generate"))).toEqual([
        expect.objectContaining({ body: { asset_keys: ["brief"], regenerate: true } }),
      ]),
    );
    expect(await screen.findByRole("button", { name: "Regenerating draft..." })).toBeDisabled();
    expect(
      screen.getByText("Writing a new version. This may take a few minutes."),
    ).toBeInTheDocument();
  });

  it("shows why a new version could not be written", async () => {
    await openDrafts(
      solutionWorld({
        assets: [brief],
        jobs: [job("brief", "failed", { error: "the draft was cut off at the token limit" })],
      }),
    );
    expect(
      await screen.findByText(
        "Could not write a new version. The draft was cut off at the token limit.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Regenerate draft" })).toBeEnabled();
  });

  it("copies the Markdown to the clipboard", async () => {
    const world = solutionWorld({ assets: [brief] });
    const { user } = await openDrafts(world);

    await user.click(screen.getByRole("button", { name: "Copy" }));
    expect(await screen.findByText("Copied to clipboard")).toBeInTheDocument();
    expect(await navigator.clipboard.readText()).toBe(draftDetail(brief).rendered_md);
  });

  it("says when the clipboard can't be written", async () => {
    const { user } = await openDrafts(solutionWorld({ assets: [brief] }));
    vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new Error("denied"));

    await user.click(screen.getByRole("button", { name: "Copy" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not copy to clipboard. Try again.",
    );
  });

  it("makes the main file the first action and puts the other formats under More formats", async () => {
    const { user } = await openDrafts(solutionWorld({ assets: [brief] }));

    // The main format is a link styled as a button, named in full, and not repeated in the menu.
    const main = screen.getByRole("link", { name: "Download Web page (.html)" });
    expect(main).toHaveAttribute("href", "/api/drafts/version-brief/render?format=html");
    expect(main).toHaveAttribute("download");
    expect(screen.queryByRole("button", { name: "Download" })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "More formats" }));
    const items = await screen.findAllByRole("menuitem");
    expect(items.map((item) => item.textContent)).toEqual(["Markdown (.md)"]);
    expect(items[0]).toHaveAttribute("href", "/api/drafts/version-brief/render?format=md");
    expect(items[0]).toHaveAttribute("download");
  });

  it("says in the header what file the asset is, from the API's label", async () => {
    await openDrafts(solutionWorld({ assets: [brief] }));

    expect(screen.getByText("Deliverable: Web page (.html)")).toBeInTheDocument();
  });

  it.each([
    { name: "Pitch deck", format: "pptx", label: "PowerPoint (.pptx)" },
    { name: "Sales play", format: "docx", label: "Word (.docx)" },
  ])("names a $name a $label file and offers it first", async ({ name, format, label }) => {
    const asset = draftSummary("brief", name, {
      formats: [format, "html", "md"],
      primary_format: format,
      renderable_formats: [format, "html", "md"],
    });
    const { user } = await openDrafts(solutionWorld({ assets: [asset] }));

    expect(screen.getByText(`Deliverable: ${label}`)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: `Download ${label}` })).toHaveAttribute(
      "href",
      `/api/drafts/version-brief/render?format=${format}`,
    );
    // The main file is not offered twice: the menu holds the others.
    await user.click(screen.getByRole("button", { name: "More formats" }));
    expect((await screen.findAllByRole("menuitem")).map((item) => item.textContent)).toEqual([
      "Web page (.html)",
      "Markdown (.md)",
    ]);
  });

  it("says the text is the working text and that the file is built from this version", async () => {
    const deck = draftSummary("brief", "Pitch deck", {
      formats: ["pptx", "md"],
      primary_format: "pptx",
      renderable_formats: ["pptx", "md"],
    });
    await openDrafts(solutionWorld({ assets: [deck] }));

    expect(
      screen.getByText(
        "This is the working text. The PowerPoint (.pptx) file is built from this version.",
      ),
    ).toBeInTheDocument();
  });

  it("shows the main format and 'Not available yet', with no button, when nothing can make it", async () => {
    const video = draftSummary("brief", "Launch video", {
      formats: ["mp4", "md"],
      primary_format: "mp4",
      renderable_formats: ["md"],
    });
    const { user } = await openDrafts(solutionWorld({ assets: [video] }));

    const draft = within(screen.getByRole("article", { name: "Launch video" }));
    expect(draft.getByText("Deliverable: Video (.mp4)")).toBeInTheDocument();
    expect(draft.getByText("Video (.mp4): Not available yet")).toBeInTheDocument();
    expect(draft.queryByRole("link", { name: /^Download/ })).not.toBeInTheDocument();
    expect(draft.queryByRole("button", { name: /^Download/ })).not.toBeInTheDocument();
    // It no longer says a file is built from this text: none can be.
    expect(
      screen.getByText(
        "This is the working text. Any file you download is built from this version.",
      ),
    ).toBeInTheDocument();
    // The formats that do work are still there.
    await user.click(screen.getByRole("button", { name: "More formats" }));
    expect((await screen.findAllByRole("menuitem")).map((item) => item.textContent)).toEqual([
      "Markdown (.md)",
    ]);
  });

  it("fetches a PDF first and saves it under the name the server chose", async () => {
    const saved = captureDownloads();
    const asked: (string | null)[] = [];
    server.use(
      http.get(PDF_URL, ({ request }) => {
        asked.push(new URL(request.url).searchParams.get("format"));
        return new HttpResponse(new Uint8Array([0x25, 0x50, 0x44, 0x46]), {
          headers: {
            "Content-Type": "application/pdf",
            "Content-Disposition": 'attachment; filename="brief-v1.pdf"',
          },
        });
      }),
    );
    const { user } = await openDrafts(solutionWorld({ assets: [pdfBrief] }));

    // The main format (HTML) is still a plain link, and PDF, in the menu, is an action: the page fetches it.
    expect(screen.getByRole("link", { name: "Download Web page (.html)" })).toHaveAttribute("href");
    await user.click(screen.getByRole("button", { name: "More formats" }));
    const items = await screen.findAllByRole("menuitem");
    expect(items.map((item) => item.textContent)).toEqual(["PDF (.pdf)"]);
    expect(items[0]).not.toHaveAttribute("href");
    await user.click(screen.getByRole("menuitem", { name: "PDF (.pdf)" }));

    await waitFor(() => expect(saved).toEqual([{ fileName: "brief-v1.pdf", href: "blob:draft" }]));
    expect(asked).toEqual(["pdf"]);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("fetches the main file first too when it is a PDF", async () => {
    const saved = captureDownloads();
    const asked: (string | null)[] = [];
    server.use(
      http.get(PDF_URL, ({ request }) => {
        asked.push(new URL(request.url).searchParams.get("format"));
        return new HttpResponse(new Uint8Array([0x25, 0x50, 0x44, 0x46]), {
          headers: { "Content-Disposition": 'attachment; filename="datasheet-v1.pdf"' },
        });
      }),
    );
    const datasheet = draftSummary("brief", "Datasheet", {
      formats: ["pdf", "html"],
      primary_format: "pdf",
      renderable_formats: ["pdf", "html"],
    });
    const { user } = await openDrafts(solutionWorld({ assets: [datasheet] }));

    // A busy server answers 503, so even the main PDF is a button the page handles, not a plain link.
    expect(screen.queryByRole("link", { name: "Download PDF (.pdf)" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Download PDF (.pdf)" }));

    await waitFor(() =>
      expect(saved).toEqual([{ fileName: "datasheet-v1.pdf", href: "blob:draft" }]),
    );
    expect(asked).toEqual(["pdf"]);
  });

  it("says so in the page when the server is too busy to print a PDF, and lets the user try again", async () => {
    const saved = captureDownloads();
    let busy = true;
    server.use(
      http.get(PDF_URL, () =>
        busy
          ? HttpResponse.json(
              { detail: "PDF printing is busy, try again in a moment" },
              { status: 503, headers: { "Retry-After": "5" } },
            )
          : new HttpResponse(new Uint8Array([0x25, 0x50, 0x44, 0x46]), {
              headers: { "Content-Disposition": 'attachment; filename="brief-v1.pdf"' },
            }),
      ),
    );
    const { user } = await openDrafts(solutionWorld({ assets: [pdfBrief] }));

    await user.click(screen.getByRole("button", { name: "More formats" }));
    await user.click(await screen.findByRole("menuitem", { name: "PDF (.pdf)" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not download PDF. Try again.",
    );
    expect(saved).toEqual([]); // not the browser's failed download, and nothing saved

    busy = false;
    await user.click(screen.getByRole("button", { name: "More formats" }));
    await user.click(await screen.findByRole("menuitem", { name: "PDF (.pdf)" }));
    await waitFor(() => expect(saved).toHaveLength(1));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument(); // the old error is gone
  });

  it("offers no download when no format can be rendered, and says the main file isn't available", async () => {
    const none = draftSummary("brief", "Brief", { renderable_formats: [] });
    await openDrafts(solutionWorld({ assets: [none] }));

    const draft = within(screen.getByRole("article", { name: "Brief" }));
    expect(draft.queryByRole("link", { name: /^Download/ })).not.toBeInTheDocument();
    expect(draft.queryByRole("button", { name: "More formats" })).not.toBeInTheDocument();
    expect(draft.getByText("Web page (.html): Not available yet")).toBeInTheDocument();
  });

  it("lets a reader read, copy and download, but not regenerate", async () => {
    await openDrafts(solutionWorld({ assets: [brief] }), viewerMe);

    const regenerate = screen.getByRole("button", { name: "Regenerate draft" });
    expect(regenerate).toBeDisabled();
    expect(regenerate).toHaveAccessibleDescription(
      "You can read this draft but not regenerate it. Contact your administrator to get access.",
    );
    expect(screen.getByRole("button", { name: "Copy" })).toBeEnabled();
    expect(screen.getByRole("link", { name: "Download Web page (.html)" })).toHaveAttribute("href");
    expect(screen.getByRole("button", { name: "More formats" })).toBeEnabled();
  });
});

describe("Tier recommendation in the viewer", () => {
  const recommendation = recommendationDraft.tier_recommendation!;
  const decider = {
    ...recommendationDraft,
    tier_recommendation: {
      ...recommendation,
      criteria: [
        {
          criterion: "Revenue impact",
          level: "Low: an add-on for existing customers",
          fits_tier: "tier_small",
          evidence: [],
        },
      ],
      neighbours: [
        { tier: "tier_big", why_not: { text: "No new market.", fact_ids: ["F:note.1"] } },
      ],
      conditions_suggested: [
        { condition: "Needs setup", reason: { text: "Admins turn it on.", fact_ids: [] } },
      ],
    },
  };

  it("shows the reasoning and sets the recommended tier only when asked", async () => {
    const world = solutionWorld({ assets: [decider] });
    const { user, calls } = await openDrafts(world);

    const panel = screen.getByRole("region", { name: "Tier recommendation" });
    expect(within(panel).getByText("Recommended: Small")).toBeInTheDocument();
    expect(within(panel).getByText("A small launch for existing customers.")).toBeInTheDocument();
    expect(within(panel).getByText("One input is missing.")).toBeInTheDocument();
    expect(within(panel).getByRole("table", { name: "Tier criteria" })).toHaveTextContent(
      "Revenue impactLow: an add-on for existing customersSmall",
    );
    expect(panel).toHaveTextContent("Big No new market.");
    expect(panel).toHaveTextContent("Needs setup Admins turn it on.");
    expect(calls.filter((call) => call.method === "PUT")).toEqual([]);

    await user.click(within(panel).getByRole("button", { name: "Use Small" }));
    expect(await within(panel).findByText("Tier set to Small")).toBeInTheDocument();
    expect(calls.filter((call) => call.method === "PUT")).toEqual([
      expect.objectContaining({ body: { tier_key: "tier_small" } }),
    ]);
  });

  it("disables Use for someone who can't set the tier, and says why", async () => {
    await openDrafts(
      solutionWorld({ assets: [decider] }),
      meWith("solution:read", "catalog:read", "asset:generate"),
    );
    const use = screen.getByRole("button", { name: "Use Small" });
    expect(use).toBeDisabled();
    expect(use).toHaveAccessibleDescription(
      "You can read this recommendation but not set the tier. Contact your administrator to get access.",
    );
  });
});
