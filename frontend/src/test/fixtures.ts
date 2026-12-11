/**
 * Typed test data. Every shape comes from the generated API types, so a changed endpoint breaks these
 * at compile time. `handlers.ts` builds the mock server from them.
 */
import type {
  ActivityEvent,
  AhaColumn,
  AhaImportResult,
  AhaPreview,
  AssetDetail,
  AssetSummary,
  AssetTypeResponse,
  AuthOptions,
  Brand,
  Branding,
  CatalogResponse,
  Fact,
  Job,
  Launch,
  LaunchDetail,
  MatrixResponse,
  Me,
  Permission,
  Plan,
  ReloadResponse,
  Solution,
  Source,
  UserEntry,
} from "@/api/types";

/** `GET /api/branding` with no catalog theme: the default every test gets (`server.ts`). */
export const emptyBranding: Branding = {
  colors: {},
  gradient: [],
  fonts: {},
  logo_url: null,
  icons: {},
};

/** A themed catalog with invented colours (no real brand in code), a logo and two pictograms. */
export const brandedTheme: Branding = {
  colors: { primary: "#5A2D91", accent: "#C0397A", surface: "#F1EEF6", dark: "#1E1030" },
  gradient: ["#5A2D91", "#F0A080"],
  fonts: { heading: "Montserrat, sans-serif", body: "Roboto, sans-serif" },
  logo_url: "/api/branding/logo?v=0123456789ab",
  icons: {
    welcome: "/api/branding/icons/welcome?v=0123456789ab",
    catalog: "/api/branding/icons/catalog?v=0123456789ab",
  },
};

const ALL_PERMISSIONS: Permission[] = [
  "solution:read",
  "context:write",
  "import:run",
  "asset:generate",
  "asset:review",
  "audit:read",
  "catalog:read",
  "catalog:admin",
  "user:admin",
];

export const adminMe: Me = {
  id: "00000000-0000-4000-8000-000000000001",
  email: "avery.admin@example.test",
  display_name: "Avery Admin",
  roles: ["admin"],
  role_info: [{ key: "admin", label: "Administrator", kind: "system" }],
  permissions: ALL_PERMISSIONS,
};

export const viewerMe: Me = {
  id: "00000000-0000-4000-8000-000000000002",
  email: "val.viewer@example.test",
  display_name: "Val Viewer",
  roles: ["viewer"],
  role_info: [{ key: "viewer", label: "Viewer", kind: "system" }],
  permissions: ["solution:read", "catalog:read"],
};

export const devUsers: Me[] = [adminMe, viewerMe];

export const devOptions: AuthOptions = {
  provider: "dev",
  dev_users: devUsers.map(({ id, display_name, roles }) => ({ id, display_name, roles })),
};

export const oidcOptions: AuthOptions = { provider: "oidc", dev_users: [] };

/** The nth event, newest first: `activityEvent(0)` is the latest. */
export function activityEvent(n: number, overrides: Partial<ActivityEvent> = {}): ActivityEvent {
  return {
    id: `event-${n}`,
    occurred_at: new Date(Date.UTC(2026, 10, 25, 12, 0, 0) - n * 60_000).toISOString(),
    actor_user_id: adminMe.id,
    actor_display: adminMe.display_name,
    action: "auth.login",
    entity_type: "user",
    entity_id: adminMe.id,
    request_id: `req-${String(n).padStart(8, "0")}`,
    ip: "127.0.0.1",
    user_agent: "test",
    details: {},
    before_hash: null,
    after_hash: null,
    ...overrides,
  };
}

/**
 * A small catalog shaped like the backend's `catalog_min`: two gates (the second a release gate), two
 * tiers, one trigger and five asset types. `catalogMatrix` is what the backend would compute from it;
 * the UI only renders it, so the tests check the cells as given.
 */
export const catalogOverview: CatalogResponse = {
  version_hash: "abc123def456",
  loaded_at: "2026-11-25T12:00:00Z",
  issues: {
    errors: 0,
    warnings: 1,
    todo_count: 2,
    items: [{ level: "warning", where: "brand/voice.md", message: "2 TODO(confirm) markers" }],
  },
  roles: [
    { key: "role_a", label: "Role A" },
    { key: "role_b", label: "Role B" },
  ],
  gates: [
    {
      key: "gate_one",
      label: "Gate One",
      short: "One",
      order: 1,
      approver_roles: ["role_a"],
      color: "#112233",
      release_gate: false,
    },
    {
      key: "gate_two",
      label: "Gate Two",
      short: "Two",
      order: 2,
      approver_roles: ["role_a", "role_b"],
      color: null,
      release_gate: true,
    },
  ],
  tiers: [
    {
      key: "tier_big",
      label: "Big",
      rank: 1,
      description: "The largest launches.",
      examples: ["An example of a big launch"],
      criteria: [{ key: "reach", label: "Reach", description: "How many customers it touches." }],
      channels: ["email"],
      timing: {
        anchor: "facts.launch_date",
        anchor_label: "Launch date",
        plan_start_days: -56,
        core_due_days: -14,
      },
    },
    {
      key: "tier_small",
      label: "Small",
      rank: 2,
      description: "The smallest launches.",
      examples: [],
      criteria: [],
      channels: [],
      timing: null,
    },
  ],
  triggers: [
    {
      key: "needs_setup",
      label: "Needs setup",
      description: "The customer has to set something up.",
      context_key: "facts.needs_setup",
      assets: ["setup_guide"],
      tiers: null,
    },
  ],
  asset_types: [
    ["brief", "Brief", "gate_one", "internal", true],
    ["classify", "Classify", "gate_one", "internal", false],
    ["deep_dive", "Deep dive", "gate_two", "external", false],
    ["extra_note", "Extra note", "gate_two", "internal", false],
    ["setup_guide", "Setup guide", "gate_two", "external", false],
  ].map(([key, name, gate, audience, foundation]) => ({
    key: String(key),
    name: String(name),
    gate: String(gate),
    audience: audience as "internal" | "external",
    family: "document",
    decides: null,
    foundation: foundation === true,
    example_count: 1,
  })),
};

const ref = (key: string, name: string) => ({ key, name });

export const catalogMatrix: MatrixResponse = {
  gates: [
    { key: "gate_one", short: "One" },
    { key: "gate_two", short: "Two" },
  ],
  rows: [
    {
      tier: { key: "tier_big", label: "Big" },
      cells: [[ref("brief", "Brief")], [ref("deep_dive", "Deep dive")]],
      optional: [ref("extra_note", "Extra note")],
      triggers: [
        { key: "needs_setup", label: "Needs setup", assets: [ref("setup_guide", "Setup guide")] },
      ],
    },
    {
      tier: { key: "tier_small", label: "Small" },
      cells: [[ref("brief", "Brief"), ref("classify", "Classify")], []],
      optional: [],
      triggers: [],
    },
  ],
  undefined_assets: ["not_there"],
};

/** The prompt carries raw HTML and a remote image on purpose: the UI shows the HTML as text and drops the image. */
export const briefAssetType: AssetTypeResponse = {
  approver_roles: ["role_a"],
  prompt_md:
    "Write a **short** brief.\n\n<script>alert(1)</script>\n\n![pixel](https://example.test/pixel.png)",
  rubric: {
    pass_threshold: 0.7,
    criteria: [{ key: "clear", title: "Clear", body_md: "Says one thing plainly." }],
  },
  examples: [
    {
      slug: "sample",
      title: "A sample brief",
      why_good: ["Short", "Grounded"],
      body_md: "Body of the sample.",
      context_summary: "",
      redacted: false,
      redactions: [],
      source: "",
      tier: null,
    },
  ],
  spec: {
    key: "brief",
    name: "Brief",
    gate: "gate_one",
    audience: "internal",
    family: "document",
    formats: ["md", "html"],
    primary_format: "md",
    effort: "medium",
    route: "writer",
    foundation: true,
    depends_on: [],
    required_context: ["facts.summary"],
    length: { words: 300 },
    approver_roles: null,
    decides: null,
  },
};

export const catalogBrand: Brand = {
  voice_md: "Plain and direct.",
  claims_md: "Only claim what is true.",
  legal_md: "Ask legal first.",
  icons: [],
  spelling: [],
  terminology: {
    product_names: [{ name: "Widget", rules: "Always capitalised", never: ["widgit"] }],
    preferred: [{ use: "customer", avoid: ["user"] }],
    banned_external: ["synergy"],
  },
  visual: {
    colors: { primary: "#112233" },
    fonts: {},
    slide: {},
    logo: null,
    ui: { gradient: [], icons: {} },
    office: { fonts: {}, font_files: {}, deck_template: null, layouts: {}, theme_colors: {} },
  },
};

export const reloadOk: ReloadResponse = {
  ok: true,
  old_hash: "abc123def456",
  new_hash: "fedcba654321",
  issues: [],
};

export const reloadRejected: ReloadResponse = {
  ok: false,
  old_hash: "abc123def456",
  new_hash: null,
  issues: [{ level: "error", where: "tiers.yaml: tiers[tier_big].core", message: "unknown asset" }],
};

/** A signed-in user who holds exactly `permissions`, to test what the UI disables. */
export const meWith = (...permissions: Permission[]): Me => ({ ...viewerMe, permissions });

/** `catalogOverview` where `classify` is the asset that recommends the tier (`decides: "tier"`). */
export const catalogWithDecider: CatalogResponse = {
  ...catalogOverview,
  asset_types: catalogOverview.asset_types.map((asset) =>
    asset.key === "classify" ? { ...asset, decides: "tier" as const } : asset,
  ),
};

export const solutionFixture: Solution = {
  id: "11111111-1111-4111-8111-111111111111",
  name: "Widget launch",
  description: null,
  tier_key: "tier_big",
  tier_set_at: "2026-12-01T10:00:00Z",
  tier_set_by_user_id: adminMe.id,
  created_by_user_id: adminMe.id,
  created_at: "2026-12-01T09:00:00Z",
  updated_at: "2026-12-02T14:30:00Z",
  launch_id: null,
  aha_solution_id: null,
  aha_reference: null,
  last_import_id: null,
  last_import_at: null,
  changed_in_last_import: false,
};

export const noTierSolution: Solution = {
  ...solutionFixture,
  tier_key: null,
  tier_set_at: null,
  tier_set_by_user_id: null,
};

export const noteSource: Source = { id: "src-note", kind: "note", label: "Kickoff note", seq: 1 };
export const docSource: Source = { id: "src-doc", kind: "document", label: "overview.md", seq: 2 };

export const solutionFacts: Fact[] = [
  {
    id: "F:note.1",
    keypath: "note.1",
    label: "Kickoff note",
    value: "Launches in March for enterprise customers.",
    version: 1,
    context_key: null,
    source: noteSource,
  },
  {
    id: "F:doc.2.overview",
    keypath: "doc.2.overview",
    label: "Overview",
    value: "Widget adds proactive outreach to every account.",
    version: 1,
    context_key: null,
    source: docSource,
  },
];

export const planItem = (
  asset_key: string,
  name: string,
  status: Plan["items"][number]["status"],
) => ({
  asset_key,
  name,
  status,
  audience: "internal" as const,
  family: "document",
  foundation: asset_key === "brief",
  gate: "gate_one",
  required_context: [],
  origin: "core" as const,
  reason: null,
});

/** What the backend plans with no tier: only the asset that recommends one. */
export const noTierPlan: Plan = {
  tier_key: null,
  items: [planItem("classify", "Classify", "plannable")],
  available_later: [],
};

/** A tier's plan with one asset in each state a row can show. */
export const tierPlan: Plan = {
  tier_key: "tier_big",
  items: [
    planItem("brief", "Brief", "plannable"),
    planItem("classify", "Classify", "plannable"),
    planItem("deep_dive", "Deep dive", "not_defined"),
    planItem("old_format", "Old format", "family_not_supported"),
  ],
  available_later: [
    { asset_key: "extra_note", name: "Extra note", why: "Optional for this tier", optional: true },
    {
      asset_key: "setup_guide",
      name: "Setup guide",
      why: "When needed: Needs setup",
      optional: false,
    },
  ],
};

export const job = (
  asset_key: string,
  status: Job["status"],
  overrides: Partial<Job> = {},
): Job => ({
  id: `job-${asset_key}`,
  asset_key,
  asset_version_id: status === "succeeded" ? `version-${asset_key}` : null,
  attempts: 1,
  created_at: "2026-12-03T09:00:00Z",
  created_by_user_id: adminMe.id,
  error: null,
  finished_at: status === "succeeded" || status === "failed" ? "2026-12-03T09:01:00Z" : null,
  snapshot_id: "snapshot-1",
  solution_id: solutionFixture.id,
  started_at: status === "queued" ? null : "2026-12-03T09:00:30Z",
  status,
  tier_key: "tier_big",
  version: status === "succeeded" ? 1 : null,
  ...overrides,
});

export const draftSummary = (
  asset_key: string,
  name: string,
  {
    context_changed = false,
    ...overrides
  }: Partial<AssetSummary> & { context_changed?: boolean } = {},
): AssetSummary => ({
  asset_key,
  name,
  audience: "internal",
  tier_recommendation: null,
  version_count: 1,
  formats: ["html", "md"],
  primary_format: "html",
  renderable_formats: ["html", "md"],
  latest: {
    id: `version-${asset_key}`,
    version: 1,
    created_at: "2026-12-03T09:01:00Z",
    created_by_user_id: adminMe.id,
    tier_key: "tier_big",
    missing_inputs: 0,
    context_changed,
    checks: {
      grounding_ok: true,
      unknown_ids: 0,
      uncited_claims: 0,
      brand_hard: 0,
      brand_soft: 0,
      tier_ok: null,
    },
  },
  ...overrides,
});

/** The tier decider's draft: it recommends `tier_small` (a person still sets the tier). */
export const recommendationDraft = draftSummary("classify", "Classify", {
  tier_recommendation: {
    recommended_tier: "tier_small",
    confidence: "medium",
    confidence_reason: { text: "One input is missing.", fact_ids: ["F:note.1"] },
    summary: { text: "A small launch for existing customers.", fact_ids: ["F:note.1"] },
    criteria: [],
    neighbours: [],
    conditions_suggested: [],
    missing_inputs: [],
  },
});

/**
 * `GET .../assets/{key}` for a draft summary: Markdown that cites the first fact, a manifest with that fact,
 * every check passing and no missing inputs. A test overrides the parts it is about.
 */
export const draftDetail = (
  asset: AssetSummary,
  overrides: Partial<AssetDetail> = {},
): AssetDetail => ({
  asset,
  catalog_version_hash: "abc123def456",
  snapshot_hash: "snapshot-hash",
  content: {},
  rendered_md: `# ${asset.name}

Widget adds proactive outreach. [F:doc.2.overview]`,
  manifest: [["F:doc.2.overview", "hash-overview"]],
  checks: {
    grounding: { ok: true, unknown_ids: [], uncited_claims: [] },
    brand: { ok: true, hard: [], soft: [] },
  },
  missing_inputs: [],
  older_versions: [],
  ...overrides,
});

const ahaColumns = (sample: string): AhaColumn[] => [
  {
    header: "Name",
    slug: "name",
    role: "recognised",
    context_key: "summary",
    has_value: true,
    sample,
  },
  {
    header: "Description",
    slug: "description",
    role: "passed_through",
    context_key: null,
    has_value: true,
    sample: "Proactive outreach",
  },
  {
    header: "Comments",
    slug: "comments",
    role: "ignored",
    context_key: null,
    has_value: true,
    sample: "Looks good to me",
  },
  {
    header: "Owner",
    slug: "owner",
    role: "passed_through",
    context_key: null,
    has_value: false,
    sample: "",
  },
];

/** An export with two sheets: `Features` (two rows, the first names the tier) and `Epics` (one row). */
export function ahaPreview(sheet = "Features", row = 0): AhaPreview {
  const label = sheet === "Epics" ? "Big epic" : ["Widget", "Gadget"][row]!;
  return {
    blob_key: "blob-1",
    sheets: [
      {
        name: "Features",
        row_count: 2,
        columns: ["Name", "Description", "Comments", "Owner"],
        missing_required: [],
        rows: [
          { index: 0, label: "Widget" },
          { index: 1, label: "Gadget" },
        ],
      },
      {
        name: "Epics",
        row_count: 1,
        columns: ["Name", "Description", "Comments", "Owner"],
        missing_required: [],
        rows: [{ index: 0, label: "Big epic" }],
      },
    ],
    selected: {
      sheet,
      row,
      label,
      tier_hint: sheet === "Features" && row === 0 ? "tier_big" : null,
      columns: ahaColumns(label),
    },
  };
}

/** What importing the first row says: two facts added, one changed, one the same. */
export const ahaImported: AhaImportResult = {
  solution_id: solutionFixture.id,
  created_solution: false,
  added: ["F:aha.name", "F:aha.description"],
  changed: ["F:aha.comments"],
  unchanged: ["F:aha.owner"],
  tier_hint: "tier_big",
  reference_changed: false,
  linked: false,
  retired: [],
  source: { id: "src-aha", kind: "aha_file", label: "Widget", seq: 3 },
};

// ---- Launches (S27b) -------------------------------------------------------------------------------------

const WRITER_PERMISSIONS: Permission[] = [
  "solution:read",
  "context:write",
  "import:run",
  "asset:generate",
  "asset:review",
  "catalog:read",
];

/** An approver-role user who owns the launch fixtures. */
export const priyaMe: Me = {
  id: "00000000-0000-4000-8000-000000000003",
  email: "priya.pmm@example.test",
  display_name: "Priya Marketing",
  roles: ["pmm"],
  role_info: [{ key: "pmm", label: "Product marketing", kind: "approver" }],
  permissions: WRITER_PERMISSIONS,
};

/** A second approver-role user: a plain member of the launch fixtures, not an owner. */
export const patMe: Me = {
  id: "00000000-0000-4000-8000-000000000004",
  email: "pat.product@example.test",
  display_name: "Pat Product",
  roles: ["product"],
  role_info: [{ key: "product", label: "Product", kind: "approver" }],
  permissions: WRITER_PERMISSIONS,
};

export const launchFixture: Launch = {
  id: "22222222-2222-4222-8222-222222222222",
  name: "R1.2027",
  description: "The first release of 2027",
  target_date: "2027-03-01",
  created_by_user_id: priyaMe.id,
  created_at: "2026-12-01T09:00:00Z",
  updated_at: "2026-12-02T14:30:00Z",
  archived_at: null,
};

/** A second launch, for the "Move to launch" choice. */
export const otherLaunchFixture: Launch = {
  ...launchFixture,
  id: "33333333-3333-4333-8333-333333333333",
  name: "R2.2027",
  description: null,
  target_date: null,
};

/** The warning the API gives a name that doesn't follow the pattern (its text is the API's, from the config). */
export const patternWarning = {
  code: "pattern" as const,
  message: "This name doesn't follow the launch naming pattern, for example R1.2027.",
  launch_id: null,
};

/** Priya owns the launch and Pat is a member. */
export const launchDetailFixture: LaunchDetail = {
  launch: launchFixture,
  members: [
    {
      id: priyaMe.id,
      display_name: priyaMe.display_name,
      role_labels: ["Product marketing"],
      role: "owner",
    },
    { id: patMe.id, display_name: patMe.display_name, role_labels: ["Product"], role: "member" },
  ],
  aliases: [{ id: "alias-1", aha_value: "R1 2027" }],
  name_warnings: [],
};

/** Two people to find in the member picker. `patMe` is already in the launch fixture, so only Casey is offered. */
export const directoryUsers: UserEntry[] = [
  { id: patMe.id, display_name: patMe.display_name, role_labels: ["Product"], email: null },
  {
    id: "00000000-0000-4000-8000-000000000005",
    display_name: "Casey Customer Success",
    role_labels: ["Customer success"],
    email: null,
  },
];

/** A solution in `launchFixture`. */
export const launchSolution: Solution = { ...solutionFixture, launch_id: launchFixture.id };
