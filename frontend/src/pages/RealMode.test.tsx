import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse, type HttpHandler } from "msw";
import { describe, expect, it } from "vitest";
import type { LlmStatus } from "@/api/types";
import { LLM_STATUS_POLL_MS } from "@/hooks/useLlmStatus";
import {
  adminMe,
  catalogWithDecider,
  draftSummary,
  job,
  launchBoard,
  launchFixture,
  solutionFixture,
  boardCell,
  withCells,
} from "@/test/fixtures";
import {
  bedrockLlmStatus,
  catalogHandlers,
  launchWorld,
  llmStatusHandler,
  mockLlmStatus,
  sessionHandlers,
  solutionHandlers,
  solutionWorld,
  type Call,
  type SolutionWorld,
} from "@/test/handlers";
import { ALPHA_ONE, board, generateCalls, openBoard } from "@/test/boardPage";
import { renderApp } from "@/test/renderApp";
import { server } from "@/test/server";

const NONE: LlmStatus = { mode: "none", model_label: null, last_seen_at: null };
const MIXED: LlmStatus = { mode: "mixed", model_label: null, last_seen_at: "2026-12-18T12:00:00Z" };
const base = `/api/solutions/${solutionFixture.id}`;

/** Open a solution on the tab as the admin, with the worker reporting `status`. */
async function openSolution({
  status = mockLlmStatus,
  tab = "plan",
  world = solutionWorld(),
  overrides = [],
}: {
  status?: LlmStatus;
  tab?: string;
  world?: SolutionWorld;
  overrides?: HttpHandler[];
} = {}) {
  const calls: Call[] = [];
  // The first handler that matches wins, so a test's own overrides come before the status default.
  server.use(
    ...overrides,
    llmStatusHandler(status),
    ...sessionHandlers({ me: adminMe }),
    http.get("*/api/catalog", () => HttpResponse.json(catalogWithDecider)),
    ...catalogHandlers(),
    ...solutionHandlers(world, calls),
  );
  const rendered = renderApp(`/solutions/${world.solution.id}?tab=${tab}`);
  await screen.findByRole("heading", { level: 1, name: world.solution.name }, { timeout: 5000 });
  return { ...rendered, world, calls };
}

/**
 * The Plan tab shows a note under "Recommend a tier" as well, so a note is found next to the button it is about:
 * the block that holds "Generate drafts".
 */
const noteBesideGenerate = () =>
  within(screen.getByRole("button", { name: "Generate drafts" }).parentElement!);

const generateCallsOf = (calls: Call[]) =>
  calls.filter((call) => call.method === "POST" && call.path === `${base}/generate`);

describe("The shell's drafting line", () => {
  it.each([
    [mockLlmStatus, "Drafts: mock model (placeholder text, free)", "mock"],
    [
      bedrockLlmStatus,
      "Drafts: Claude on Amazon Bedrock, anthropic.claude-test (costs money)",
      "bedrock",
    ],
    [NONE, "No worker is running: drafts wait in the queue", "none"],
    [MIXED, "Workers disagree: check the worker windows", "mixed"],
  ])("says what drafts are written by: %j", async (status, words, mode) => {
    await openSolution({ status });

    const line = await screen.findByText(words);
    expect(line.closest("p")).toHaveAttribute("data-mode", mode);
    // An icon and words, never colour alone: the icon is decoration and the words carry it.
    expect(line.closest("p")?.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
  });

  it("is on every page, not only the ones that draft", async () => {
    server.use(llmStatusHandler(bedrockLlmStatus), ...sessionHandlers({ me: adminMe }));

    renderApp("/");

    expect(await screen.findByText(/Drafts: Claude on Amazon Bedrock/)).toBeInTheDocument();
  });

  it("reads again when the window gets focus, so a worker restarted in real mode shows", async () => {
    let current: LlmStatus = mockLlmStatus;
    await openSolution({
      overrides: [http.get("*/api/llm/status", () => HttpResponse.json(current))],
    });
    expect(await screen.findByText(/Drafts: mock model/)).toBeInTheDocument();

    current = bedrockLlmStatus;
    window.dispatchEvent(new Event("visibilitychange"));

    expect(await screen.findByText(/Drafts: Claude on Amazon Bedrock/)).toBeInTheDocument();
    expect(screen.queryByText(/Drafts: mock model/)).not.toBeInTheDocument();
  });

  it("also reads it again every 15 seconds", async () => {
    const { queryClient } = await openSolution();
    await screen.findByText(/Drafts: mock model/);

    const status = queryClient.getQueryCache().find({ queryKey: ["llm", "status"] });

    expect(status?.observers[0]?.options.refetchInterval).toBe(LLM_STATUS_POLL_MS);
    expect(LLM_STATUS_POLL_MS).toBe(15_000);
  });

  it("says so when the status can't be read, and does not guess", async () => {
    await openSolution({
      overrides: [http.get("*/api/llm/status", () => HttpResponse.json({}, { status: 500 }))],
    });

    expect(
      await screen.findByText("Could not check which model writes drafts"),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Drafts: mock model/)).not.toBeInTheDocument();
  });
});

describe("Plan tab: Generate drafts", () => {
  it("in mock mode says drafts are placeholder text and asks for nothing extra", async () => {
    const { user, calls } = await openSolution();

    await screen.findByRole("button", { name: "Generate drafts" });
    await waitFor(() =>
      expect(
        noteBesideGenerate().getByText("Mock mode: drafts are placeholder text."),
      ).toBeVisible(),
    );
    await user.click(screen.getByRole("button", { name: "Generate drafts" }));

    await waitFor(() => expect(generateCallsOf(calls)).toHaveLength(1));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("in real mode names the calls, asks first and sends nothing until the person agrees", async () => {
    const { user, calls } = await openSolution({ status: bedrockLlmStatus });
    // The plan has two assets with no draft (the API's own count, `to_draft`).
    expect(
      await screen.findByText(
        "This makes 2 calls to Amazon Bedrock (anthropic.claude-test) and costs money.",
      ),
    ).toBeInTheDocument();

    const generate = screen.getByRole("button", { name: "Generate drafts" });
    await user.click(generate);

    const dialog = await screen.findByRole("dialog", { name: "Draft 2 assets with Claude?" });
    expect(
      within(dialog).getByText(
        "This makes 2 calls to Amazon Bedrock (anthropic.claude-test) and costs money.",
      ),
    ).toBeInTheDocument();
    expect(generateCallsOf(calls)).toHaveLength(0);

    // Cancel sends nothing and gives focus back to the button.
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(generateCallsOf(calls)).toHaveLength(0);
    expect(generate).toHaveFocus();

    await user.click(generate);
    await user.click(
      within(await screen.findByRole("dialog")).getByRole("button", {
        name: "Draft 2 assets with Claude",
      }),
    );
    await waitFor(() => expect(generateCallsOf(calls)).toHaveLength(1));
    expect(generateCallsOf(calls)[0]!.body).toEqual({ asset_keys: null, regenerate: false });
  });

  it("counts only the assets with no draft: one call when one asset already has a draft", async () => {
    const world = solutionWorld({ assets: [draftSummary("brief", "Brief")] });
    const { user } = await openSolution({ status: bedrockLlmStatus, world });

    await user.click(await screen.findByRole("button", { name: "Generate drafts" }));

    expect(
      await screen.findByRole("dialog", { name: "Draft 1 asset with Claude?" }),
    ).toBeInTheDocument();
  });

  it("asks nothing when the plan has nothing to draft, because no call would be made", async () => {
    const world = solutionWorld({
      assets: [draftSummary("brief", "Brief"), draftSummary("classify", "Classify")],
    });
    const { user, calls } = await openSolution({ status: bedrockLlmStatus, world });

    await user.click(await screen.findByRole("button", { name: "Generate drafts" }));

    await waitFor(() => expect(generateCallsOf(calls)).toHaveLength(1));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("with no worker running says the drafts will wait, and asks for nothing", async () => {
    const { user, calls } = await openSolution({ status: NONE });

    await screen.findByRole("button", { name: "Generate drafts" });
    await waitFor(() =>
      expect(
        noteBesideGenerate().getByText(
          "No worker is running: the drafts will wait in the queue until one starts.",
        ),
      ).toBeVisible(),
    );
    await user.click(screen.getByRole("button", { name: "Generate drafts" }));

    await waitFor(() => expect(generateCallsOf(calls)).toHaveLength(1));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("with workers that disagree warns that a draft may cost money, and asks first", async () => {
    const { user, calls } = await openSolution({ status: MIXED });

    await screen.findByRole("button", { name: "Generate drafts" });
    await waitFor(() =>
      expect(
        noteBesideGenerate().getByText(
          /Workers disagree: check the worker windows\. A draft may call/,
        ),
      ).toBeVisible(),
    );
    await user.click(screen.getByRole("button", { name: "Generate drafts" }));

    const dialog = await screen.findByRole("dialog", { name: "Draft 2 assets with Claude?" });
    expect(
      within(dialog).getByText(/The workers disagree, so this may make 2 calls/),
    ).toBeInTheDocument();
    expect(generateCallsOf(calls)).toHaveLength(0);
  });

  it("asks first when the status can't be read: not knowing counts as real", async () => {
    const { user, calls } = await openSolution({
      overrides: [http.get("*/api/llm/status", () => HttpResponse.json({}, { status: 500 }))],
    });
    await screen.findByText("Could not check which model writes drafts");

    await user.click(screen.getByRole("button", { name: "Generate drafts" }));

    const dialog = await screen.findByRole("dialog", { name: "Draft 2 assets with Claude?" });
    expect(
      within(dialog).getByText(
        "Could not check which model writes drafts. This may make 2 calls to Amazon Bedrock, which costs money.",
      ),
    ).toBeInTheDocument();
    expect(generateCallsOf(calls)).toHaveLength(0);
    await user.click(within(dialog).getByRole("button", { name: "Draft 2 assets with Claude" }));
    await waitFor(() => expect(generateCallsOf(calls)).toHaveLength(1));
  });

  it("asks before recommending a tier, which is one call", async () => {
    const world = solutionWorld({ solution: { ...solutionFixture, tier_key: null } });
    const { user, calls } = await openSolution({ status: bedrockLlmStatus, world });

    await user.click(await screen.findByRole("button", { name: "Recommend a tier" }));

    const dialog = await screen.findByRole("dialog", { name: "Recommend a tier with Claude?" });
    expect(within(dialog).getByText(/This makes 1 call to Amazon Bedrock/)).toBeInTheDocument();
    expect(generateCallsOf(calls)).toHaveLength(0);
    await user.click(within(dialog).getByRole("button", { name: "Recommend a tier with Claude" }));
    await waitFor(() => expect(generateCallsOf(calls)).toHaveLength(1));
  });

  it("asks before retrying a failed draft, which is one call", async () => {
    const world = solutionWorld({
      jobs: [job("brief", "failed", { error: "the model call failed" })],
    });
    const { user, calls } = await openSolution({ status: bedrockLlmStatus, world });

    await user.click(await screen.findByRole("button", { name: "Retry draft for Brief" }));

    const dialog = await screen.findByRole("dialog", {
      name: "Write the Brief draft again with Claude?",
    });
    expect(generateCallsOf(calls)).toHaveLength(0);
    await user.click(within(dialog).getByRole("button", { name: "Retry with Claude" }));
    await waitFor(() => expect(generateCallsOf(calls)).toHaveLength(1));
    expect(generateCallsOf(calls)[0]!.body).toEqual({ asset_keys: ["brief"], regenerate: true });
  });
});

describe("Draft viewer", () => {
  const drafted = () => solutionWorld({ assets: [draftSummary("brief", "Brief")] });

  it("says a mock draft is placeholder text, not written by a model", async () => {
    await openSolution({ tab: "drafts", world: drafted() });

    expect(
      await screen.findByText("Mock draft: placeholder text, not written by a model"),
    ).toBeInTheDocument();
  });

  it("names the model that wrote a real draft", async () => {
    // The viewer reads the version it shows (`latest`); the asset's own `written_by` is the same value.
    const writtenBy = { kind: "model", label: "anthropic.claude-test" } as const;
    const summary = draftSummary("brief", "Brief");
    const world = solutionWorld({
      assets: [
        { ...summary, written_by: writtenBy, latest: { ...summary.latest, written_by: writtenBy } },
      ],
    });
    await openSolution({ tab: "drafts", world });

    expect(await screen.findByText("Written by anthropic.claude-test")).toBeInTheDocument();
    expect(screen.queryByText(/Mock draft/)).not.toBeInTheDocument();
  });

  it("says nothing about the author when no call was logged for the version", async () => {
    const summary = draftSummary("brief", "Brief");
    const world = solutionWorld({
      assets: [{ ...summary, written_by: null, latest: { ...summary.latest, written_by: null } }],
    });
    await openSolution({ tab: "drafts", world });

    await screen.findByRole("heading", { name: "Brief", level: 3 });
    expect(screen.queryByText(/Written by|Mock draft/)).not.toBeInTheDocument();
  });

  it("in mock mode regenerates at once and says drafts are placeholder text", async () => {
    const { user, calls } = await openSolution({ tab: "drafts", world: drafted() });
    expect(await screen.findByText("Mock mode: drafts are placeholder text.")).toBeInTheDocument();

    await user.click(await screen.findByRole("button", { name: "Regenerate draft" }));

    await waitFor(() => expect(generateCallsOf(calls)).toHaveLength(1));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("in real mode asks before it regenerates, naming the one call", async () => {
    const { user, calls } = await openSolution({
      status: bedrockLlmStatus,
      tab: "drafts",
      world: drafted(),
    });

    await user.click(await screen.findByRole("button", { name: "Regenerate draft" }));

    const dialog = await screen.findByRole("dialog", {
      name: "Write this draft again with Claude?",
    });
    expect(within(dialog).getByText(/This makes 1 call to Amazon Bedrock/)).toBeInTheDocument();
    expect(generateCallsOf(calls)).toHaveLength(0);
    await user.click(within(dialog).getByRole("button", { name: "Regenerate with Claude" }));
    await waitFor(() => expect(generateCallsOf(calls)).toHaveLength(1));
    expect(generateCallsOf(calls)[0]!.body).toEqual({ asset_keys: ["brief"], regenerate: true });
  });

  it("in real mode asks before it updates a stale draft too", async () => {
    const world = solutionWorld({
      assets: [draftSummary("brief", "Brief", { freshness: { stale: true, severity: "minor" } })],
    });
    const { user, calls } = await openSolution({ status: bedrockLlmStatus, tab: "drafts", world });

    await user.click(await screen.findByRole("button", { name: "Update draft" }));

    expect(
      await screen.findByRole("dialog", { name: "Update this draft with Claude?" }),
    ).toBeInTheDocument();
    expect(generateCallsOf(calls)).toHaveLength(0);
  });
});

describe("Launch board dialogs", () => {
  const stale = withCells(launchBoard, [
    boardCell(ALPHA_ONE, "brief", "needs_update", { severity: "major" }),
  ]);

  it("Draft missing assets: in real mode the button says Claude and the dialog names the calls", async () => {
    server.use(llmStatusHandler(bedrockLlmStatus));
    const { user, calls } = openBoard();
    await board();

    await user.click(screen.getByRole("button", { name: "Draft missing assets" }));

    const dialog = await screen.findByRole("dialog", { name: /Draft 2 assets for 2 solutions\?/ });
    expect(
      within(dialog).getByText(
        "This makes 2 calls to Amazon Bedrock (anthropic.claude-test) and costs money.",
      ),
    ).toBeInTheDocument();
    expect(generateCalls(calls)).toHaveLength(1); // the dry run only
    await user.click(within(dialog).getByRole("button", { name: "Draft 2 assets with Claude" }));
    await waitFor(() => expect(generateCalls(calls)).toHaveLength(2));
    expect(generateCalls(calls)[1]!.body).toMatchObject({ dry_run: false });
  });

  it("Draft missing assets: in mock mode it is the old button and says the drafts are placeholder text", async () => {
    const { user } = openBoard();
    await board();

    await user.click(screen.getByRole("button", { name: "Draft missing assets" }));

    const dialog = await screen.findByRole("dialog", { name: /Draft 2 assets for 2 solutions\?/ });
    expect(within(dialog).getByText("Mock mode: drafts are placeholder text.")).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Draft 2 assets" })).toBeInTheDocument();
    expect(within(dialog).queryByText(/costs money/)).not.toBeInTheDocument();
  });

  it("Draft missing assets: with no worker the dialog says the drafts will wait", async () => {
    server.use(llmStatusHandler(NONE));
    const { user } = openBoard();
    await board();

    await user.click(screen.getByRole("button", { name: "Draft missing assets" }));

    const dialog = await screen.findByRole("dialog", { name: /Draft 2 assets for 2 solutions\?/ });
    expect(
      within(dialog).getByText(
        "No worker is running: the drafts will wait in the queue until one starts.",
      ),
    ).toBeInTheDocument();
  });

  it("Update drafts: in real mode the button says Claude and the dialog names the calls", async () => {
    server.use(llmStatusHandler(bedrockLlmStatus));
    const { user } = openBoard({ world: launchWorld({ boards: { [launchFixture.id]: stale } }) });
    await board();

    await user.click(screen.getByRole("button", { name: "Update drafts" }));

    const dialog = await screen.findByRole("dialog", { name: /Update 1 draft for 1 solution\?/ });
    expect(
      within(dialog).getByText(
        "This makes 1 call to Amazon Bedrock (anthropic.claude-test) and costs money.",
      ),
    ).toBeInTheDocument();
    expect(
      within(dialog).getByRole("button", { name: "Update 1 draft with Claude" }),
    ).toBeInTheDocument();
  });
});
