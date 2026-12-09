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
  Branding,
  Fact,
  Job,
  Me,
  PackSummary,
  Plan,
  Solution,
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
  draftDetail,
  emptyBranding,
  planItem,
  reloadOk,
  solutionFacts,
  solutionFixture,
  tierPlan,
} from "./fixtures";

const NOT_SIGNED_IN = { detail: "Not authenticated" };

/** `GET /api/branding`. Every page asks for it, so `server.ts` installs the empty theme by default. */
export function brandingHandler(branding: Branding = emptyBranding): HttpHandler {
  return http.get("*/api/branding", () => HttpResponse.json(branding));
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
}

/** One request a solution handler received, for a test to check what was sent. */
export interface Call {
  method: string;
  path: string;
  body?: unknown;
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
  const record = async (request: Request) => {
    const url = new URL(request.url);
    const text = request.headers.get("content-type")?.includes("json")
      ? await request.json()
      : undefined;
    calls.push({ method: request.method, path: url.pathname, body: text });
    return text;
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
    http.get(`${base}/plan`, () => HttpResponse.json(world.plan)),
    http.get(`${base}/jobs`, () => HttpResponse.json(world.jobs)),
    http.get(`${base}/assets`, () => HttpResponse.json(world.assets)),
    http.get(`${base}/pack/summary`, () =>
      HttpResponse.json(
        world.pack ?? {
          solution_id: world.solution.id,
          drafts: world.assets.length,
          by_status: world.assets.length
            ? [
                {
                  status: "draft_not_approved",
                  label: "Draft, not approved",
                  count: world.assets.length,
                },
              ]
            : [],
          missing: [],
        },
      ),
    ),
    http.get(`${base}/assets/:assetKey`, ({ params }) => {
      const key = String(params.assetKey);
      const summary = world.assets.find((asset) => asset.asset_key === key);
      if (!summary)
        return HttpResponse.json({ detail: "no draft of that asset yet" }, { status: 404 });
      return HttpResponse.json(world.details[key] ?? draftDetail(summary));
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
