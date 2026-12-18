/**
 * MSW handlers for the endpoints the app shell uses, built from the typed fixtures. Paths start with `*`
 * because the shared client's base URL differs between the app (relative) and the tests (`http://localhost`).
 */
import { http, HttpResponse, type HttpHandler } from "msw";
import type {
  ActivityEvent,
  AssetDetail,
  AssetSummary,
  AuthOptions,
  Board,
  BoardCell,
  Branding,
  Fact,
  Freshness,
  ImportRecord,
  Job,
  Launch,
  LaunchDetail,
  LaunchGenerateRequest,
  LaunchGenerateResult,
  LaunchImportResult,
  LaunchPreview,
  LlmStatus,
  Me,
  NameWarning,
  PackSummary,
  Plan,
  ReviewAction,
  ReviewEntry,
  ReviewState,
  Severity,
  Solution,
  SolutionChanges,
  SolutionImpact,
  UserEntry,
} from "@/api/types";
import {
  ahaImported,
  ahaPreview,
  briefAssetType,
  catalogBrand,
  catalogMatrix,
  catalogOverview,
  devOptions,
  devUsers,
  directoryUsers,
  draftDetail,
  emptyBoard,
  emptyBranding,
  emptyReadiness,
  freshnessOf,
  importImpact,
  importRecord,
  launchBoard,
  launchChanges,
  launchDetailFixture,
  launchFixture,
  launchImported,
  launchPreview,
  launchSolution,
  otherLaunchFixture,
  planItem,
  priyaMe,
  reloadOk,
  REVIEW_STATE_LABEL,
  solutionFacts,
  solutionFixture,
  tierPlan,
  withCells,
} from "./fixtures";

const NOT_SIGNED_IN = { detail: "Not authenticated" };

/** `GET /api/branding`. Every page asks for it, so `server.ts` installs the empty theme by default. */
export function brandingHandler(branding: Branding = emptyBranding): HttpHandler {
  return http.get("*/api/branding", () => HttpResponse.json(branding));
}

/** What a mock worker reports: placeholder drafts. `server.ts` installs it, so every page has an answer. */
export const mockLlmStatus: LlmStatus = {
  mode: "mock",
  model_label: null,
  last_seen_at: "2026-12-18T12:00:00Z",
};

/** What a worker started for real calls reports. */
export const bedrockLlmStatus: LlmStatus = {
  mode: "bedrock",
  model_label: "anthropic.claude-test",
  last_seen_at: "2026-12-18T12:00:00Z",
};

/** `GET /api/llm/status` (S46e): which model the worker drafts with. A test passes `bedrockLlmStatus`, a `none`... */
export function llmStatusHandler(status: LlmStatus = mockLlmStatus): HttpHandler {
  return http.get("*/api/llm/status", () => HttpResponse.json(status));
}

export const healthHandler = http.get("*/api/health", () =>
  HttpResponse.json({
    status: "ok",
    version: "0.0.0",
    env: "test",
    db: "ok",
    catalog: "ok",
    catalog_version: "0123456789ab",
  }),
);

/**
 * The two lists the Home dashboard reads (`GET /api/launches`, `GET /api/solutions`), both empty. `server.ts`
 * installs them, so a test that lands on Home with no launch data of its own still has an answer.
 */
export const emptyDashboardHandlers: HttpHandler[] = [
  http.get("*/api/launches", () => HttpResponse.json([])),
  http.get("*/api/solutions", () => HttpResponse.json([])),
];

/**
 * Sign-in state for one test. `me` is who the session starts as (`null`: nobody). Logging in as one of
 * `users` switches `/api/auth/me` to that user, and logging out clears it, like the real cookie does.
 */
export function sessionHandlers({
  me,
  options = devOptions,
  users = devUsers,
}: {
  me: Me | null;
  options?: AuthOptions;
  users?: Me[];
}): HttpHandler[] {
  let current = me;
  return [
    http.get("*/api/auth/me", () =>
      current ? HttpResponse.json(current) : HttpResponse.json(NOT_SIGNED_IN, { status: 401 }),
    ),
    http.get("*/api/auth/options", () => HttpResponse.json(options)),
    http.post("*/api/auth/dev/login", async ({ request }) => {
      const { user_id } = (await request.json()) as { user_id: string };
      const user = users.find((candidate) => candidate.id === user_id);
      if (!user) return HttpResponse.json({ detail: "not found" }, { status: 404 });
      current = user;
      return HttpResponse.json(user);
    }),
    http.post("*/api/auth/logout", () => {
      current = null;
      return new HttpResponse(null, { status: 204 });
    }),
  ];
}

/**
 * Both activity endpoints, paged by `pageSize` with the cursor being the offset of the next page. The
 * query strings of the requests received are pushed to `requests`, so a test can check what was asked.
 */
export function activityHandlers({
  all = [],
  mine = [],
  pageSize = 2,
  requests = [],
}: {
  all?: ActivityEvent[];
  mine?: ActivityEvent[];
  pageSize?: number;
  requests?: URLSearchParams[];
}): HttpHandler[] {
  const serve = (events: ActivityEvent[]) => (info: { request: Request }) => {
    const params = new URL(info.request.url).searchParams;
    requests.push(params);
    const start = Number(params.get("cursor") ?? 0);
    const end = start + pageSize;
    return HttpResponse.json({
      items: events.slice(start, end),
      next_cursor: end < events.length ? String(end) : null,
    });
  };
  return [http.get("*/api/activity/me", serve(mine)), http.get("*/api/activity", serve(all))];
}

/** The five catalog endpoints, serving `catalogOverview`, `catalogMatrix`, `briefAssetType` and `catalogBrand`. */
export function catalogHandlers(): HttpHandler[] {
  return [
    http.get("*/api/catalog", () => HttpResponse.json(catalogOverview)),
    http.get("*/api/catalog/matrix", () => HttpResponse.json(catalogMatrix)),
    http.get("*/api/catalog/brand", () => HttpResponse.json(catalogBrand)),
    http.get("*/api/catalog/asset-types/:key", ({ params }) =>
      params.key === briefAssetType.spec.key
        ? HttpResponse.json(briefAssetType)
        : HttpResponse.json({ detail: "no such asset type" }, { status: 404 }),
    ),
    http.post("*/api/catalog/reload", () => HttpResponse.json(reloadOk)),
  ];
}

/** The state with no catalog loaded: every read answers 404 `no catalog loaded`; a reload still works. */
export function noCatalogHandlers(): HttpHandler[] {
  const none = () => HttpResponse.json({ detail: "no catalog loaded" }, { status: 404 });
  return [
    http.get("*/api/catalog", none),
    http.get("*/api/catalog/matrix", none),
    http.get("*/api/catalog/brand", none),
    http.post("*/api/catalog/reload", () => HttpResponse.json(reloadOk)),
  ];
}

/** What the solution endpoints answer. A test changes it (or a handler does) to move the state forward. */
export interface SolutionWorld {
  solution: Solution;
  facts: Fact[];
  plan: Plan;
  jobs: Job[];
  assets: AssetSummary[];
  /** Each draft in full, by asset key. An asset listed in `assets` without one gets `draftDetail(summary)`. */
  details: Record<string, AssetDetail>;
  /** `GET .../pack/summary`. Left out, it is every listed draft with the one status and nothing missing. */
  pack?: PackSummary;
  /** `GET .../assets/{key}/reviews`: each asset's decisions, oldest first. A decision posted adds to it. */
  reviews?: Record<string, ReviewEntry[]>;
  /** Who a posted decision is by. Left out, it is Priya (`priyaMe`). */
  reviewer?: Me;
  /**
   * `GET /api/asset-versions/{id}/freshness`, by version ID. A draft listed in `assets` with no entry is up to
   * date. A keep or a deferral posted changes it (and the draft's own summary) the way the API does.
   */
  freshness?: Record<string, Freshness>;
}

/** Where a decision leaves a draft: the API's transition table, as test data. */
const AFTER_DECISION: Record<ReviewAction, ReviewState> = {
  approve: "approved",
  request_changes: "changes_requested",
  reopen: "ready_for_review",
};

/** The moment every decision made through the handlers happened (a fixed time, so a date is the same in any run). */
export const DECIDED_AT = "2026-12-15T12:00:00Z";

/** One request a solution handler received, for a test to check what was sent. */
export interface Call {
  method: string;
  path: string;
  body?: unknown;
}

const PACK_STATUS: Record<ReviewState, { status: string; label: string }> = {
  ready_for_review: { status: "draft_not_approved", label: "Draft, not approved" },
  changes_requested: { status: "changes_requested", label: "Changes requested" },
  approved: { status: "approved", label: "Approved" },
};

/** What `GET .../pack/summary` says when a test sets none: every listed draft by its review state, nothing missing. */
function defaultPackSummary(world: SolutionWorld): PackSummary {
  const states = (Object.keys(PACK_STATUS) as ReviewState[]).filter((state) =>
    world.assets.some((asset) => asset.review_state === state),
  );
  return {
    solution_id: world.solution.id,
    drafts: world.assets.length,
    by_status: states.map((state) => ({
      ...PACK_STATUS[state],
      count: world.assets.filter((asset) => asset.review_state === state).length,
    })),
    missing: [],
  };
}

/** Records a write in `calls` (method, path and JSON body) and returns the body, for a handler to use. */
function recorder(calls: Call[]) {
  return async (request: Request) => {
    const url = new URL(request.url);
    const body = request.headers.get("content-type")?.includes("json")
      ? await request.json()
      : undefined;
    calls.push({ method: request.method, path: url.pathname, body });
    return body;
  };
}

/** A solution with a tier, two sources of facts, a plan with one asset in each state, and no jobs or drafts yet. */
export function solutionWorld(overrides: Partial<SolutionWorld> = {}): SolutionWorld {
  return {
    solution: solutionFixture,
    facts: [...solutionFacts],
    plan: tierPlan,
    jobs: [],
    assets: [],
    details: {},
    ...overrides,
  };
}

/**
 * The solution, plan, jobs and drafts endpoints over one `world`. Reads answer from it. Writes record a
 * `Call` and answer like the backend does (201 for a created note, 204 for a removed source); the ones that
 * change what a later read returns (tier, facts) update the world too. `POST generate` only records: a test
 * decides which jobs appear (`world.jobs = ...`, or its own `GET .../jobs` handler for a sequence).
 */
export function solutionHandlers(world: SolutionWorld, calls: Call[] = []): HttpHandler[] {
  const base = "*/api/solutions/:id";
  const record = recorder(calls);
  // A keep or a deferral changes the draft's own freshness summary too, which the list and the badge read.
  const settle = (summary: AssetSummary, next: Freshness) => {
    world.freshness = { ...world.freshness, [summary.latest.id]: next };
    const latest = {
      ...summary.latest,
      freshness: {
        stale: next.stale,
        severity: next.severity,
        changed_count: next.changed_count,
        cited_total: next.cited_total,
        deferred: next.deferred,
      },
    };
    const updated: AssetSummary = { ...summary, latest };
    world.assets = world.assets.map((asset) => (asset === summary ? updated : asset));
    const detail = world.details[summary.asset_key];
    if (detail) world.details[summary.asset_key] = { ...detail, asset: updated };
  };
  return [
    http.get("*/api/solutions", () => HttpResponse.json([world.solution])),
    http.post("*/api/solutions", async ({ request }) => {
      const body = (await record(request)) as { name: string };
      return HttpResponse.json(
        { ...world.solution, id: "new-solution", name: body.name },
        { status: 201 },
      );
    }),
    http.get(base, () => HttpResponse.json(world.solution)),
    http.get(`${base}/facts`, () => HttpResponse.json(world.facts)),
    // `to_draft` is the API's count of what a plain Generate drafts: the plannable assets with no draft yet.
    http.get(`${base}/plan`, () =>
      HttpResponse.json({
        ...world.plan,
        to_draft: world.plan.tier_key
          ? world.plan.items.filter(
              (item) =>
                item.status === "plannable" &&
                !world.assets.some((asset) => asset.asset_key === item.asset_key),
            ).length
          : 0,
      }),
    ),
    http.get(`${base}/jobs`, () => HttpResponse.json(world.jobs)),
    http.get(`${base}/assets`, () => HttpResponse.json(world.assets)),
    http.get(`${base}/pack/summary`, () =>
      HttpResponse.json(world.pack ?? defaultPackSummary(world)),
    ),
    http.get(`${base}/assets/:assetKey`, ({ params }) => {
      const key = String(params.assetKey);
      const summary = world.assets.find((asset) => asset.asset_key === key);
      if (!summary)
        return HttpResponse.json({ detail: "no draft of that asset yet" }, { status: 404 });
      return HttpResponse.json(world.details[key] ?? draftDetail(summary));
    }),
    http.get(`${base}/assets/:assetKey/reviews`, ({ params }) =>
      HttpResponse.json(world.reviews?.[String(params.assetKey)] ?? []),
    ),
    // A decision moves the draft the way the API's table does, so the next read shows it: the asset, its
    // history and (for `can_review`) who may act next. Who may decide is the test's `can_review`, not decided here.
    http.post("*/api/asset-versions/:versionId/review", async ({ request, params }) => {
      const body = (await record(request)) as { decision: ReviewAction; comment?: string | null };
      const summary = world.assets.find((asset) => asset.latest.id === params.versionId);
      if (!summary) return HttpResponse.json({ detail: "no such draft" }, { status: 404 });
      const person = world.reviewer ?? priyaMe;
      const state = AFTER_DECISION[body.decision];
      const stamp = {
        review_state: state,
        reviewed_by: { id: person.id, display_name: person.display_name },
        reviewed_at: DECIDED_AT,
      };
      const next: AssetSummary = {
        ...summary,
        ...stamp,
        can_review: state !== "changes_requested",
        latest: { ...summary.latest, ...stamp },
      };
      world.assets = world.assets.map((asset) => (asset === summary ? next : asset));
      const detail = world.details[summary.asset_key];
      if (detail) world.details[summary.asset_key] = { ...detail, asset: next };
      const history = world.reviews?.[summary.asset_key] ?? [];
      world.reviews = {
        ...world.reviews,
        [summary.asset_key]: [
          ...history,
          {
            version: summary.latest.version,
            decision: body.decision,
            comment: body.comment ?? "",
            reviewer: {
              id: person.id,
              display_name: person.display_name,
              role_labels: person.role_info.map((role) => role.label),
            },
            at: DECIDED_AT,
          },
        ],
      };
      return HttpResponse.json({
        state,
        label: REVIEW_STATE_LABEL[state],
        decided_by: { id: person.id, display_name: person.display_name },
        decided_at: DECIDED_AT,
      });
    }),
    http.get("*/api/asset-versions/:versionId/freshness", ({ params }) => {
      const summary = world.assets.find((asset) => asset.latest.id === params.versionId);
      if (!summary) return HttpResponse.json({ detail: "no such draft" }, { status: 404 });
      return HttpResponse.json(world.freshness?.[summary.latest.id] ?? freshnessOf(summary));
    }),
    // A keep answers the way the API does: 403 for someone who can't keep it (`can_keep` is the test's data), 422
    // for a blank reason. It makes the draft up to date and leaves its review state alone.
    http.post("*/api/asset-versions/:versionId/keep", async ({ request, params }) => {
      const body = (await record(request)) as { reason?: string | null };
      const summary = world.assets.find((asset) => asset.latest.id === params.versionId);
      if (!summary) return HttpResponse.json({ detail: "no such draft" }, { status: 404 });
      const current = world.freshness?.[summary.latest.id] ?? freshnessOf(summary);
      if (!current.can_keep) {
        return HttpResponse.json(
          { detail: "only Product marketing can keep this draft as it is" },
          { status: 403 },
        );
      }
      if (!body.reason?.trim())
        return HttpResponse.json({ detail: "a reason is required" }, { status: 422 });
      const person = world.reviewer ?? priyaMe;
      const entry = {
        kind: "keep" as const,
        reason: body.reason,
        at: DECIDED_AT,
        by: { id: person.id, display_name: person.display_name },
      };
      settle(summary, {
        ...current,
        stale: false,
        severity: null,
        stale_since: null,
        changed: [],
        removed: [],
        added_required: [],
        tier_changed: false,
        changed_count: 0,
        can_keep: false,
        history: [...current.history, entry],
      });
      return HttpResponse.json(entry);
    }),
    http.post("*/api/asset-versions/:versionId/defer", async ({ request, params }) => {
      const body = (await record(request)) as { reason?: string | null };
      const summary = world.assets.find((asset) => asset.latest.id === params.versionId);
      if (!summary) return HttpResponse.json({ detail: "no such draft" }, { status: 404 });
      const current = world.freshness?.[summary.latest.id] ?? freshnessOf(summary);
      if (!current.stale) {
        return HttpResponse.json({ detail: "the draft is up to date" }, { status: 409 });
      }
      const person = world.reviewer ?? priyaMe;
      const entry = {
        kind: "defer" as const,
        reason: body.reason ?? "",
        at: DECIDED_AT,
        by: { id: person.id, display_name: person.display_name },
      };
      settle(summary, { ...current, deferred: true, history: [...current.history, entry] });
      return HttpResponse.json(entry);
    }),
    http.post(`${base}/notes`, async ({ request }) => {
      await record(request);
      return HttpResponse.json({ ...world.facts[0], id: "F:note.9" }, { status: 201 });
    }),
    http.put(`${base}/tier`, async ({ request }) => {
      const body = (await record(request)) as { tier_key: string };
      world.solution = { ...world.solution, tier_key: body.tier_key };
      return HttpResponse.json(world.solution);
    }),
    // Moves the asset between the plan and "available later", as the backend's plan does for an opt-in.
    http.put(`${base}/optional-assets/:assetKey`, async ({ request, params }) => {
      const body = (await record(request)) as { opted_in: boolean };
      const key = String(params.assetKey);
      const { items, available_later: later } = world.plan;
      if (body.opted_in) {
        const entry = later.find((asset) => asset.asset_key === key);
        if (entry) {
          world.plan = {
            ...world.plan,
            items: [
              ...items,
              {
                ...planItem(key, entry.name, "plannable"),
                origin: "opt_in",
                reason: "Planned because: included for this solution",
              },
            ],
            available_later: later.filter((asset) => asset.asset_key !== key),
          };
        }
      } else {
        const item = items.find((planned) => planned.asset_key === key);
        if (item) {
          world.plan = {
            ...world.plan,
            items: items.filter((planned) => planned.asset_key !== key),
            available_later: [
              ...later,
              { asset_key: key, name: item.name, why: "Optional for this tier", optional: true },
            ],
          };
        }
      }
      return HttpResponse.json({ asset_key: key, opted_in: body.opted_in });
    }),
    http.post(`${base}/generate`, async ({ request }) => {
      await record(request);
      return HttpResponse.json({ jobs: world.jobs }, { status: 202 });
    }),
    http.delete(`${base}/sources/:sourceId`, async ({ request, params }) => {
      await record(request);
      world.facts = world.facts.filter((fact) => fact.source.id !== params.sourceId);
      return new HttpResponse(null, { status: 204 });
    }),
  ];
}

/**
 * The two Aha! endpoints. A preview answers from `ahaPreview(sheet, row)` and records the sheet and row it was
 * asked for (`null` when absent); an import records its body and answers `ahaImported`. A test that needs another
 * answer puts its own handler first with `server.use`.
 */
export function ahaHandlers(calls: Call[] = []): HttpHandler[] {
  return [
    http.post("*/api/aha/preview", ({ request }) => {
      const params = new URL(request.url).searchParams;
      const sheet = params.get("sheet");
      const row = params.get("row");
      calls.push({ method: "POST", path: "/api/aha/preview", body: { sheet, row } });
      return HttpResponse.json(
        ahaPreview(sheet ?? undefined, row === null ? undefined : Number(row)),
      );
    }),
    http.post("*/api/aha/import", async ({ request }) => {
      calls.push({ method: "POST", path: "/api/aha/import", body: await request.json() });
      return HttpResponse.json(ahaImported);
    }),
  ];
}

/** How bad each severity is, for a test's `min_severity`: the API's order, written down as test data. */
const SEVERITY_RANK: Record<Severity, number> = { minor: 0, moderate: 1, major: 2 };

/** What the launch endpoints answer. A test changes it (or a handler does) to move the state forward. */
export interface LaunchWorld {
  /** `GET /api/launches`: every launch (archived ones are left out). */
  launches: Launch[];
  /** `GET /api/launches/:id`, by launch ID. A launch with no entry answers 404, as an unknown launch does. */
  details: Record<string, LaunchDetail>;
  /** `GET /api/solutions`: every solution the person can open, in a launch or not. */
  solutions: Solution[];
  /** The people the member picker finds (`GET /api/users`). */
  users: UserEntry[];
  /** The warnings that creating a launch answers with. */
  createWarnings: NameWarning[];
  /** `GET /api/launches/:id/board`, by launch ID, and the readiness each launch in the list carries. */
  boards: Record<string, Board>;
  /** The most drafts one launch-wide request may queue (the API's `GTM_LAUNCH_GENERATE_MAX_JOBS`). */
  generateCap: number;
  /** Above this many assets still to draft in the launch the answer says `review_first` (`GTM_LAUNCH_GENERATE_REVIEW_ABOVE`). */
  reviewAbove: number;
  /** `GET /api/launches/:id/activity`, for any launch. */
  activity: ActivityEvent[];
}

/** Two launches (Priya owns both, Peyton is a member of the first) and one solution in the first. */
export function launchWorld(overrides: Partial<LaunchWorld> = {}): LaunchWorld {
  return {
    launches: [launchFixture, otherLaunchFixture],
    details: {
      [launchFixture.id]: launchDetailFixture,
      [otherLaunchFixture.id]: {
        launch: otherLaunchFixture,
        members: [launchDetailFixture.members[0]!],
        aliases: [],
        name_warnings: [],
      },
    },
    solutions: [launchSolution],
    users: directoryUsers,
    createWarnings: [],
    boards: { [launchFixture.id]: launchBoard, [otherLaunchFixture.id]: emptyBoard },
    generateCap: 25,
    reviewAbove: 100,
    activity: [],
    ...overrides,
  };
}

/**
 * The launch endpoints over one `world`, plus `GET /api/solutions` (every solution in `world.solutions`),
 * `PUT .../tier` and `PUT .../launch`, which change a solution there. Reads answer from the world, and a
 * write records a `Call` and changes it the way the backend would. Creating a launch makes `new-launch`
 * (owned by the first member of `launchDetailFixture`); creating a solution in a launch makes
 * `new-solution`. Put `solutionHandlers(...)` after these when a test opens a solution's page.
 */
export function launchHandlers(world: LaunchWorld, calls: Call[] = []): HttpHandler[] {
  const record = recorder(calls);
  const base = "*/api/launches/:id";
  const gone = () => HttpResponse.json({ detail: "no such launch" }, { status: 404 });
  const setLaunch = (launch: Launch) => {
    world.launches = world.launches.map((known) => (known.id === launch.id ? launch : known));
    const detail = world.details[launch.id];
    if (detail) world.details[launch.id] = { ...detail, launch };
  };
  const setSolution = (id: string, change: Partial<Solution>) => {
    world.solutions = world.solutions.map((s) => (s.id === id ? { ...s, ...change } : s));
    return world.solutions.find((s) => s.id === id);
  };

  return [
    http.get("*/api/launches", () =>
      HttpResponse.json(
        world.launches
          .filter((launch) => !launch.archived_at)
          .map((launch) => ({
            ...launch,
            readiness: world.boards[launch.id]?.summary ?? emptyReadiness,
          })),
      ),
    ),
    http.post("*/api/launches", async ({ request }) => {
      const body = (await record(request)) as {
        name: string;
        description: string | null;
        target_date: string | null;
      };
      if (world.launches.some((launch) => launch.name === body.name)) {
        return HttpResponse.json(
          { detail: "a launch with this name already exists" },
          { status: 409 },
        );
      }
      const launch: Launch = {
        ...launchFixture,
        id: "new-launch",
        name: body.name,
        description: body.description,
        target_date: body.target_date,
      };
      world.launches = [launch, ...world.launches];
      world.details[launch.id] = {
        launch,
        members: [launchDetailFixture.members[0]!],
        aliases: [],
        name_warnings: world.createWarnings,
      };
      return HttpResponse.json({ launch, warnings: world.createWarnings }, { status: 201 });
    }),
    http.get(base, ({ params }) => {
      const detail = world.details[String(params.id)];
      return detail ? HttpResponse.json(detail) : gone();
    }),
    http.patch(base, async ({ request, params }) => {
      const body = (await record(request)) as { name: string };
      const detail = world.details[String(params.id)];
      if (!detail) return gone();
      setLaunch({ ...detail.launch, name: body.name });
      return HttpResponse.json(world.details[String(params.id)]);
    }),
    http.post(`${base}/archive`, async ({ request, params }) => {
      await record(request);
      const detail = world.details[String(params.id)];
      if (!detail) return gone();
      const archived = { ...detail.launch, archived_at: "2026-12-11T09:00:00Z" };
      setLaunch(archived);
      return HttpResponse.json(archived);
    }),
    http.post(`${base}/members`, async ({ request, params }) => {
      const body = (await record(request)) as { user_id: string; role: "owner" | "member" };
      const detail = world.details[String(params.id)];
      const user = world.users.find((candidate) => candidate.id === body.user_id);
      if (!detail) return gone();
      if (!user) return HttpResponse.json({ detail: "no such user" }, { status: 422 });
      const member = {
        id: user.id,
        display_name: user.display_name,
        role_labels: user.role_labels,
        role: body.role,
      };
      world.details[String(params.id)] = {
        ...detail,
        members: [...detail.members.filter((known) => known.id !== user.id), member],
      };
      return HttpResponse.json(member, { status: 201 });
    }),
    http.delete(`${base}/members/:userId`, async ({ request, params }) => {
      await record(request);
      const detail = world.details[String(params.id)];
      if (!detail) return gone();
      const member = detail.members.find((known) => known.id === params.userId);
      const owners = detail.members.filter((known) => known.role === "owner");
      if (member?.role === "owner" && owners.length === 1) {
        return HttpResponse.json(
          { detail: "the last owner can't be removed: make someone else an owner first" },
          { status: 409 },
        );
      }
      world.details[String(params.id)] = {
        ...detail,
        members: detail.members.filter((known) => known.id !== params.userId),
      };
      return new HttpResponse(null, { status: 204 });
    }),
    http.delete(`${base}/aliases/:aliasId`, async ({ request, params }) => {
      await record(request);
      const detail = world.details[String(params.id)];
      if (!detail) return gone();
      world.details[String(params.id)] = {
        ...detail,
        aliases: detail.aliases.filter((alias) => alias.id !== params.aliasId),
      };
      return new HttpResponse(null, { status: 204 });
    }),
    http.post(`${base}/solutions`, async ({ request, params }) => {
      const body = (await record(request)) as { name: string };
      const created: Solution = {
        ...launchSolution,
        id: "new-solution",
        name: body.name,
        tier_key: null,
        launch_id: String(params.id),
      };
      world.solutions = [created, ...world.solutions];
      return HttpResponse.json(created, { status: 201 });
    }),
    http.get(`${base}/board`, ({ params }) => {
      const board = world.boards[String(params.id)];
      return board ? HttpResponse.json(board) : gone();
    }),
    http.post(`${base}/generate`, async ({ request, params }) => {
      const body = (await record(request)) as LaunchGenerateRequest;
      const id = String(params.id);
      const board = world.boards[id];
      if (!board) return gone();
      // Scope `missing`: a cell that is still to draft. Scope `needs_update`: a stale cell at `min_severity` or
      // worse, a deferred one only when asked. Either way for the solutions and assets named (all when none are).
      const staleCell = (cell: BoardCell) =>
        (cell.status === "needs_update" || cell.status === "approved_needs_update") &&
        (!cell.deferred || body.include_deferred) &&
        (!body.min_severity ||
          (cell.severity !== null &&
            SEVERITY_RANK[cell.severity] >= SEVERITY_RANK[body.min_severity]));
      const wanted = board.cells.filter(
        (cell) =>
          (body.scope === "needs_update" ? staleCell(cell) : cell.status === "to_draft") &&
          (!body.solution_ids || body.solution_ids.includes(cell.solution_id)) &&
          (!body.asset_keys || body.asset_keys.includes(cell.asset_key)),
      );
      // The whole launch, read before this request changes anything (not just the selection).
      const launchMissing = board.cells.filter((cell) => cell.status === "to_draft").length;
      const counts: Record<string, number> = {};
      for (const cell of wanted) counts[cell.solution_id] = (counts[cell.solution_id] ?? 0) + 1;
      const result: LaunchGenerateResult = {
        jobs: wanted.map((cell, index) => ({
          solution_id: cell.solution_id,
          asset_key: cell.asset_key,
          job_id: body.dry_run ? null : `job-${index}`,
        })),
        counts_by_solution: counts,
        total: wanted.length,
        capped: wanted.length > world.generateCap,
        cap: world.generateCap,
        launch_missing: launchMissing,
        review_first: launchMissing > world.reviewAbove,
        skipped: [],
      };
      if (body.dry_run) return HttpResponse.json(result, { status: 200 });
      if (result.capped) {
        return HttpResponse.json(
          {
            detail: `this would queue ${result.total} drafts, more than the limit of ${world.generateCap} for one request: choose fewer solutions or assets`,
            cap: world.generateCap,
            total: result.total,
          },
          { status: 422 },
        );
      }
      // The worker has not run yet: the cells are queued, which the board calls drafting.
      world.boards[id] = withCells(
        board,
        board.cells.map((cell) =>
          wanted.includes(cell)
            ? {
                ...cell,
                status: "drafting",
                label: "Drafting",
                job_status: "queued",
                severity: null,
                deferred: false,
              }
            : cell,
        ),
      );
      return HttpResponse.json(result, { status: 202 });
    }),
    http.get(`${base}/activity`, ({ request }) => {
      const start = Number(new URL(request.url).searchParams.get("cursor") ?? 0);
      const end = start + 50;
      return HttpResponse.json({
        items: world.activity.slice(start, end),
        next_cursor: end < world.activity.length ? String(end) : null,
      });
    }),
    http.get("*/api/users", ({ request }) => {
      const q = new URL(request.url).searchParams.get("q") ?? "";
      calls.push({ method: "GET", path: "/api/users", body: { q } });
      return HttpResponse.json(
        world.users.filter((user) => user.display_name.toLowerCase().includes(q.toLowerCase())),
      );
    }),
    http.get("*/api/solutions", () => HttpResponse.json(world.solutions)),
    http.put("*/api/solutions/:id/launch", async ({ request, params }) => {
      const body = (await record(request)) as { launch_id: string | null };
      const moved = setSolution(String(params.id), { launch_id: body.launch_id });
      return moved ? HttpResponse.json(moved) : HttpResponse.json({}, { status: 404 });
    }),
    http.put("*/api/solutions/:id/tier", async ({ request, params }) => {
      const body = (await record(request)) as { tier_key: string };
      const changed = setSolution(String(params.id), { tier_key: body.tier_key });
      return changed ? HttpResponse.json(changed) : HttpResponse.json({}, { status: 404 });
    }),
  ];
}

/** What the launch import endpoints answer. A test changes it to move the state forward. */
export interface ImportWorld {
  /** `POST /api/aha/launch-preview`: the answer for the whole file. The handler pages it and applies `launch_id`. */
  preview: LaunchPreview;
  /** `POST /api/aha/launch-import`. */
  result: LaunchImportResult;
  /** `GET /api/launches/:id/imports`, for any launch. */
  imports: ImportRecord[];
  /** `GET /api/launches/:id/imports/:importId/changes`, for any launch. */
  changes: SolutionChanges[];
  /** `GET /api/launches/:id/imports/:importId/impact`, for any launch. */
  impact: SolutionImpact[];
}

export function importWorld(overrides: Partial<ImportWorld> = {}): ImportWorld {
  return {
    preview: launchPreview,
    result: launchImported,
    imports: [importRecord],
    changes: launchChanges,
    impact: importImpact,
    ...overrides,
  };
}

/**
 * The launch import endpoints over one `world`. A preview records the query it was asked (`page`, `page_size`,
 * `launch_id`, `sheet`; absent ones are `null`) and answers one page of the world's rows, keeping only the
 * groups that match `launch_id` when it is given. An import records its JSON body. Put these before
 * `launchHandlers(...)` in a `server.use` call only if both are needed: their paths don't overlap.
 */
export function importHandlers(world: ImportWorld, calls: Call[] = []): HttpHandler[] {
  return [
    http.post("*/api/aha/launch-preview", ({ request }) => {
      const query = new URL(request.url).searchParams;
      const page = Number(query.get("page") ?? 1);
      const size = Number(query.get("page_size") ?? 50);
      const launchId = query.get("launch_id");
      calls.push({
        method: "POST",
        path: "/api/aha/launch-preview",
        body: { page, page_size: size, launch_id: launchId, sheet: query.get("sheet") },
      });
      const groups = world.preview.groups.filter(
        (group) =>
          !launchId ||
          (["exact", "alias"].includes(group.match.kind) && group.match.launch_id === launchId),
      );
      const kept = new Set(groups.map((group) => group.normalized));
      const rows = world.preview.rows.filter((row) => kept.has(row.group));
      return HttpResponse.json({
        ...world.preview,
        groups,
        rows: rows.slice((page - 1) * size, page * size),
        total_rows: rows.length,
        page,
        page_size: size,
      });
    }),
    http.post("*/api/aha/launch-import", async ({ request }) => {
      calls.push({
        method: "POST",
        path: "/api/aha/launch-import",
        body: await request.json(),
      });
      return HttpResponse.json(world.result);
    }),
    http.get("*/api/launches/:id/imports", () => HttpResponse.json(world.imports)),
    http.get("*/api/launches/:id/imports/:importId/changes", () =>
      HttpResponse.json(world.changes),
    ),
    http.get("*/api/launches/:id/imports/:importId/impact", () => HttpResponse.json(world.impact)),
  ];
}
