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
  Board,
  BoardCell,
  BoardColumn,
  BoardRow,
  Brand,
  Branding,
  CatalogResponse,
  CellStatus,
  Coverage,
  Fact,
  FactChange,
  FactCounts,
  Freshness,
  FreshnessChange,
  FreshnessSummary,
  ImportRecord,
  Job,
  Launch,
  LaunchDetail,
  LaunchImportResult,
  LaunchPreview,
  LaunchPreviewGroup,
  LaunchPreviewRow,
  MatrixResponse,
  Me,
  Permission,
  Plan,
  Readiness,
  ReloadResponse,
  ReviewState,
  RoleRef,
  RoleSummary,
  Solution,
  SolutionChanges,
  SolutionImpact,
  Source,
  TierSummary,
  UserEntry,
  WrittenBy,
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

/**
 * What the API calls each file format (the backend's `FORMAT_LABELS`). Test data only: the UI keeps no such
 * list, it prints the labels it is sent.
 */
export const FORMAT_NAMES: Record<string, string> = {
  html: "Web page (.html)",
  md: "Markdown (.md)",
  json: "JSON (.json)",
  docx: "Word (.docx)",
  pptx: "PowerPoint (.pptx)",
  pdf: "PDF (.pdf)",
  mp4: "Video (.mp4)",
};

export const planItem = (
  asset_key: string,
  name: string,
  status: Plan["items"][number]["status"],
  primary_format: string | null = status === "not_defined" ? null : "md",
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
  primary_format,
  primary_format_label: primary_format ? (FORMAT_NAMES[primary_format] ?? primary_format) : null,
});

/** What the backend plans with no tier: only the asset that recommends one. */
export const noTierPlan: Plan = {
  tier_key: null,
  items: [planItem("classify", "Classify", "plannable")],
  available_later: [],
  to_draft: 0,
};

/** A tier's plan with one asset in each state a row can show. */
export const tierPlan: Plan = {
  tier_key: "tier_big",
  to_draft: 2,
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

/** Who wrote a draft in the fixtures: the mock, as the API says it for a placeholder draft. */
export const MOCK_WRITTEN_BY: WrittenBy = { kind: "mock", label: "mock" };

export const draftSummary = (
  asset_key: string,
  name: string,
  {
    freshness,
    ...overrides
  }: Partial<AssetSummary> & { freshness?: Partial<FreshnessSummary> } = {},
): AssetSummary => {
  const formats = overrides.formats ?? ["html", "md"];
  const primary = overrides.primary_format === undefined ? "html" : overrides.primary_format;
  return {
    asset_key,
    name,
    audience: "internal",
    tier_recommendation: null,
    version_count: 1,
    formats,
    primary_format: primary,
    // The names the API would send for these formats, unless a test sets them.
    primary_format_label: primary ? (FORMAT_NAMES[primary] ?? primary) : null,
    format_labels: Object.fromEntries(
      [...new Set([...formats, ...(overrides.renderable_formats ?? [])])].map((format) => [
        format,
        FORMAT_NAMES[format] ?? format,
      ]),
    ),
    renderable_formats: ["html", "md"],
    review_state: "ready_for_review",
    reviewed_by: null,
    reviewed_at: null,
    // Who may review it (a role of the fixtures' catalog) and whether the signed-in person may. Nobody may by
    // default: a test of a decision sets `can_review: true`.
    approver_roles: [{ key: "pmm", label: "Product marketing" }],
    can_review: false,
    latest: {
      id: `version-${asset_key}`,
      version: 1,
      created_at: "2026-12-03T09:01:00Z",
      created_by_user_id: adminMe.id,
      tier_key: "tier_big",
      missing_inputs: 0,
      checks: {
        grounding_ok: true,
        unknown_ids: 0,
        uncited_claims: 0,
        brand_hard: 0,
        brand_soft: 0,
        tier_ok: null,
      },
      freshness: {
        stale: false,
        severity: null,
        changed_count: 0,
        cited_total: 1,
        deferred: false,
        ...freshness,
      },
      review_state: "ready_for_review",
      reviewed_by: null,
      reviewed_at: null,
      written_by: MOCK_WRITTEN_BY,
    },
    written_by: MOCK_WRITTEN_BY,
    ...overrides,
  };
};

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

/** A cited fact that changed: Priya's import rewrote it. `ratio` is how much of the text is different. */
export const changedFact = (overrides: Partial<FreshnessChange> = {}): FreshnessChange => ({
  keypath: "aha.description",
  label: "Description",
  kind: "changed",
  old: "Reports by email.",
  new: "Reports by email, weekly.",
  change_ratio: 0.38,
  changed_by: { id: priyaMe.id, display_name: priyaMe.display_name },
  import_id: "import-1",
  at: "2026-12-11T10:30:00Z",
  ...overrides,
});

/**
 * `GET /api/asset-versions/{id}/freshness` for a draft: what its summary says (`latest.freshness`, up to date
 * unless a test made it stale), with no changes listed. A test that wants them gives
 * `freshnessOf(summary, { changed: [changedFact()] })`.
 */
export const freshnessOf = (
  asset: AssetSummary,
  overrides: Partial<Freshness> = {},
): Freshness => ({
  version_id: asset.latest.id,
  solution_id: solutionFixture.id,
  asset_key: asset.asset_key,
  version: asset.latest.version,
  is_latest: true,
  ...asset.latest.freshness,
  stale_since: asset.latest.freshness.stale ? "2026-12-11T10:30:00Z" : null,
  fingerprint: "fingerprint-1",
  changed: [],
  removed: [],
  added_required: [],
  tier_changed: false,
  can_keep: false,
  history: [],
  ...overrides,
});

/** The impact of "import-1": two stale drafts of "Scheduled report email". "Guided setup" was created, so has none. */
export const importImpact: SolutionImpact[] = [
  {
    solution_id: "sol-2",
    solution_name: "Scheduled report email",
    assets: [
      {
        asset_key: "brief",
        severity: "major",
        changed_facts: ["aha.comments"],
        deferred: false,
        review_state: "approved",
      },
      {
        asset_key: "deep_dive",
        severity: "minor",
        changed_facts: ["aha.description"],
        deferred: true,
        review_state: "ready_for_review",
      },
    ],
  },
];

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
export const peytonMe: Me = {
  id: "00000000-0000-4000-8000-000000000009",
  email: "peyton.enablement@example.test",
  display_name: "Peyton Enablement",
  roles: ["enablement"],
  role_info: [{ key: "enablement", label: "Enablement", kind: "approver" }],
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

/** Priya owns the launch and Peyton is a member. */
export const launchDetailFixture: LaunchDetail = {
  launch: launchFixture,
  members: [
    {
      id: priyaMe.id,
      display_name: priyaMe.display_name,
      role_labels: ["Product marketing"],
      role: "owner",
    },
    {
      id: peytonMe.id,
      display_name: peytonMe.display_name,
      role_labels: ["Enablement"],
      role: "member",
    },
  ],
  aliases: [{ id: "alias-1", aha_value: "R1 2027" }],
  name_warnings: [],
};

/** Two people to find in the member picker. `peytonMe` is already in the launch fixture, so only Casey is offered. */
export const directoryUsers: UserEntry[] = [
  {
    id: peytonMe.id,
    display_name: peytonMe.display_name,
    role_labels: ["Enablement"],
    email: null,
  },
  {
    id: "00000000-0000-4000-8000-000000000005",
    display_name: "Casey Colleague",
    role_labels: ["Product marketing"],
    email: null,
  },
];

/** A solution in `launchFixture`. */
export const launchSolution: Solution = { ...solutionFixture, launch_id: launchFixture.id };

// ---- Launch import wizard (S27d) ---------------------------------------------------------------------------

const counts = (added = 0, changed = 0, retired = 0, unchanged = 0): FactCounts => ({
  added,
  changed,
  retired,
  unchanged,
});

/** A preview row. The IDs are 19 digits, like Aha!'s; `group` is the row's normalised launch name. */
export function previewRow(
  index: number,
  label: string,
  group: string,
  overrides: Partial<LaunchPreviewRow> = {},
): LaunchPreviewRow {
  return {
    index,
    label,
    group,
    aha_solution_id: `71000000000000000${String(index + 1).padStart(2, "0")}`,
    aha_reference: `SOL-${index + 1}`,
    match: "new",
    solution_id: null,
    current_launch_id: null,
    current_launch_name: null,
    moves: false,
    tier_hint: null,
    blocked_reason: null,
    facts: counts(4),
    ...overrides,
  };
}

const exactGroup = (value: string, launch: Launch, rowCount: number): LaunchPreviewGroup => ({
  aha_value: value,
  normalized: value.toLowerCase(),
  row_count: rowCount,
  conforms: true,
  match: { kind: "exact", launch_id: launch.id, launch_name: launch.name, suggestion: null },
  default_target: { launch_id: launch.id },
  needs_choice: false,
});

/**
 * A preview shaped like the one the backend's `launch_groups.csv` gives when `R1.2027` and `R2.2027` are
 * launches, but written by hand and not the same file (it has more rows, and its conflict and missing-ID rows
 * are made up): one group for `R1.2027`, a near match for `R1 2027`, an off-pattern name, a backlog value, a
 * blank and `R2.2027`. Row 1 updates a solution, row 6 is blocked by a conflict, row 7 would move a solution
 * out of `R1.2027` and row 8 has no Solution ID. Nothing checks that it stays like the real answer, so a
 * backend change to the preview needs this updated by hand.
 */
export const launchPreview: LaunchPreview = {
  blob_key: "blob-launch",
  sheet: "Report",
  sheets: [{ name: "Report", row_count: 9, columns: [], missing_required: [], rows: [] }],
  total_rows: 9,
  page: 1,
  page_size: 200,
  groups: [
    exactGroup("R1.2027", launchFixture, 4),
    {
      aha_value: "R1 2027",
      normalized: "r1 2027",
      row_count: 1,
      conforms: false,
      match: {
        kind: "near",
        launch_id: launchFixture.id,
        launch_name: launchFixture.name,
        suggestion: launchFixture.name,
      },
      default_target: "skip",
      needs_choice: true,
    },
    {
      aha_value: "WF-R-5 2027 R!",
      normalized: "wf-r-5 2027 r!",
      row_count: 1,
      conforms: false,
      match: { kind: "none", launch_id: null, launch_name: null, suggestion: null },
      default_target: { create: { name: "WF-R-5 2027 R!" } },
      needs_choice: false,
    },
    {
      aha_value: "Parking lot",
      normalized: "parking lot",
      row_count: 1,
      conforms: false,
      match: { kind: "non_launch", launch_id: null, launch_name: null, suggestion: null },
      default_target: "skip",
      needs_choice: false,
    },
    {
      aha_value: "",
      normalized: "",
      row_count: 1,
      conforms: false,
      match: { kind: "none", launch_id: null, launch_name: null, suggestion: null },
      default_target: "skip",
      needs_choice: false,
    },
    exactGroup("R2.2027", otherLaunchFixture, 1),
  ],
  rows: [
    previewRow(0, "Guided setup", "r1.2027", { tier_hint: "tier_big" }),
    previewRow(1, "Scheduled report email", "r1.2027", {
      match: "update",
      solution_id: "sol-2",
      current_launch_id: launchFixture.id,
      current_launch_name: launchFixture.name,
      facts: counts(0, 1),
    }),
    previewRow(2, "Status page", "r1 2027"),
    previewRow(3, "Audit export", "wf-r-5 2027 r!"),
    previewRow(4, "Dark mode", "parking lot"),
    previewRow(5, "Saved filters", ""),
    previewRow(6, "Webhooks", "r1.2027", {
      match: "conflict",
      blocked_reason: "Its Solution ID and its reference # belong to different solutions.",
    }),
    previewRow(7, "Bulk edit", "r2.2027", {
      match: "update",
      solution_id: "sol-8",
      current_launch_id: launchFixture.id,
      current_launch_name: launchFixture.name,
      moves: true,
      facts: counts(0, 2),
      tier_hint: "tier_big",
    }),
    previewRow(8, "Orphan row", "r1.2027", {
      aha_solution_id: null,
      aha_reference: null,
      match: "missing_id",
      blocked_reason: "This row has no Solution ID or no Solution reference #.",
      facts: counts(),
    }),
  ],
};

/** The 422 an export without the required columns gets. The generated client types no body for it. */
export const missingColumnsBody = {
  detail: "the sheet has no Solution ID or Solution reference # column",
  missing_required: ["Solution ID", "Solution reference #"],
  expected_headers: { solution_id: ["Solution ID"], solution_reference: ["Solution reference #"] },
};

/** What importing `launchPreview` as it first shows answers: three solutions created, one updated. */
export const launchImported: LaunchImportResult = {
  import_id: "import-1",
  launches_created: [],
  solutions_created: [{ index: 0, launch_id: launchFixture.id, solution_id: "sol-1" }],
  solutions_updated: [
    { index: 1, solution_id: "sol-2", linked: false, reference_changed: false, unchanged: false },
  ],
  solutions_moved: [],
  tiers_set: [],
  tiers_not_applied: [],
  skipped: [],
};

const change = (
  kind: FactChange["kind"],
  keypath: string,
  label: string,
  old: string | null,
  value: string | null,
  ratio = 0,
): FactChange => ({ kind, keypath, label, old, new: value, change_ratio: ratio });

/** The report for `launchImported` in `launchFixture`: one solution created, one with a changed and a retired fact. */
export const launchChanges: SolutionChanges[] = [
  {
    solution_id: "sol-1",
    solution_name: "Guided setup",
    aha_reference: "SOL-1",
    outcome: "created",
    facts: [change("added", "aha.description", "Description", null, "A step-by-step checklist.")],
  },
  {
    solution_id: "sol-2",
    solution_name: "Scheduled report email",
    aha_reference: "SOL-2",
    outcome: "updated",
    facts: [
      change(
        "changed",
        "aha.description",
        "Description",
        "Reports by email.",
        "Reports by email, weekly.",
        0.38,
      ),
      change("retired", "aha.comments", "Comments", "Looks good.", null),
    ],
  },
];

export const importRecord: ImportRecord = {
  id: "import-1",
  at: "2026-12-11T10:30:00Z",
  filename: "aha_launch_mix.xlsx",
  sheet: "Report",
  imported_by: { id: priyaMe.id, display_name: priyaMe.display_name },
  summary: {
    solutions_created: 1,
    solutions_updated: 1,
    solutions_unchanged: 0,
    facts_added: 1,
    facts_changed: 1,
    facts_retired: 1,
  },
};

// ---- Launch board (S27f) -----------------------------------------------------------------------------------

const CELL_LABELS: Record<CellStatus, string> = {
  not_available: "Not available",
  to_draft: "To draft",
  drafting: "Drafting",
  draft_failed: "Draft failed",
  ready_for_review: "Ready for review",
  changes_requested: "Changes requested",
  approved: "Approved",
  needs_update: "Needs update",
  approved_needs_update: "Approved, needs update",
};

/** The label the API sends for each review state (sentence case). A test fixture, so a drift in the UI's own copy shows. */
export const REVIEW_STATE_LABEL: Record<ReviewState, string> = {
  ready_for_review: "Ready for review",
  changes_requested: "Changes requested",
  approved: "Approved",
};

/**
 * What the API's `summarize` answers for `cells`: one entry per status in work order (zeros included),
 * `plannable` is every cell but the not-available ones, `done` counts approved cells, and `ready_for_my_review`
 * the ready cells the person can review. Test data only: the UI never computes this, it reads it.
 */
export function readinessOf(cells: BoardCell[]): Readiness {
  const plannable = cells.filter((cell) => cell.status !== "not_available").length;
  const done = cells.filter((cell) => cell.status === "approved").length;
  return {
    counts_by_status: (Object.keys(CELL_LABELS) as CellStatus[]).map((status) => ({
      status,
      label: CELL_LABELS[status],
      count: cells.filter((cell) => cell.status === status).length,
    })),
    plannable,
    done,
    percent_done: plannable === 0 ? 0 : Math.round((done / plannable) * 100),
    ready_for_my_review: cells.filter(
      (cell) => cell.can_review && cell.status === "ready_for_review",
    ).length,
  };
}

export const emptyReadiness: Readiness = readinessOf([]);

/** A cell. A draft has a version, a drafter and a time; the other statuses have none. */
export function boardCell(
  solutionId: string,
  assetKey: string,
  status: CellStatus,
  overrides: Partial<BoardCell> = {},
): BoardCell {
  const drafted = status === "ready_for_review";
  return {
    solution_id: solutionId,
    asset_key: assetKey,
    status,
    label: CELL_LABELS[status],
    version: drafted ? 1 : null,
    version_id: drafted ? `version-${solutionId}-${assetKey}` : null,
    job_status: drafted
      ? "succeeded"
      : status === "drafting"
        ? "queued"
        : status === "draft_failed"
          ? "failed"
          : null,
    drafted_by: drafted ? { id: priyaMe.id, display_name: priyaMe.display_name } : null,
    drafted_at: drafted ? "2026-12-12T10:00:00Z" : null,
    reviewed_by: null,
    reviewed_at: null,
    can_review: false,
    severity: null,
    deferred: false,
    stale_since: null,
    last_change_by: null,
    ...overrides,
  };
}

/** The catalog's tiers in the order the API lists them (the highest first); a row's tier names one of them. */
const TIER_ORDER = ["tier_big", "tier_small", "tier_minor"];

/**
 * What the API's `by_tier` would say for these rows and cells: the tiers that have a solution in the catalog's
 * order, no tier last, each with its solutions and the counts over their cells. Test data only.
 */
export function tierSummaries(rows: BoardRow[], cells: BoardCell[]): TierSummary[] {
  const keyOf = (row: BoardRow) => (row.tier_label ? row.tier_key : null);
  const keys = [...new Set(rows.map(keyOf))].sort(
    (a, b) =>
      (a === null ? Infinity : TIER_ORDER.indexOf(a)) -
      (b === null ? Infinity : TIER_ORDER.indexOf(b)),
  );
  return keys.map((key) => {
    const members = rows.filter((row) => keyOf(row) === key);
    const ids = new Set(members.map((row) => row.solution_id));
    return {
      tier_key: key,
      tier_label: members[0]!.tier_label ?? "No tier set",
      solutions: members.length,
      readiness: readinessOf(cells.filter((cell) => ids.has(cell.solution_id))),
    };
  });
}

/**
 * What the API's `by_role` would say: a row per approver role in the order the columns first name them, over
 * the cells of the columns that list it. A column two roles share counts under each. Test data only.
 */
export function roleSummaries(columns: BoardColumn[], cells: BoardCell[]): RoleSummary[] {
  const roles = new Map<string, RoleRef>();
  for (const column of columns) {
    for (const role of column.approver_roles) roles.set(role.key, role);
  }
  return [...roles.values()].map((role) => {
    const keys = new Set(
      columns
        .filter((column) => column.approver_roles.some((r) => r.key === role.key))
        .map((column) => column.asset_key),
    );
    return { role, readiness: readinessOf(cells.filter((cell) => keys.has(cell.asset_key))) };
  });
}

/** The same board with other cells and the summaries the API would give them. */
export const withCells = (board: Board, cells: BoardCell[]): Board => ({
  ...board,
  cells,
  summary: readinessOf(cells),
  by_tier: tierSummaries(board.rows, cells),
  by_role: roleSummaries(board.columns, cells),
});

const PMM: RoleRef = { key: "pmm", label: "Product marketing" };
const ENABLEMENT: RoleRef = { key: "enablement", label: "Enablement" };

/**
 * The launch board's columns, each with who approves it and the file it is meant to be, as the API sends them.
 * Nobody in the launch holds the Battlecard's role, and the Webinar's asset type is not defined yet (no
 * approver, no file).
 */
export const boardColumns: BoardColumn[] = [
  {
    asset_key: "brief",
    name: "Brief",
    audience: "internal",
    gate: "g1",
    foundation: true,
    approver_roles: [PMM],
    primary_format: "md",
    primary_format_label: FORMAT_NAMES.md!,
  },
  {
    asset_key: "datasheet",
    name: "Datasheet",
    audience: "external",
    gate: "g1",
    foundation: false,
    approver_roles: [PMM, ENABLEMENT],
    primary_format: "pdf",
    primary_format_label: FORMAT_NAMES.pdf!,
  },
  {
    asset_key: "battlecard",
    name: "Battlecard",
    audience: "internal",
    gate: "g1",
    foundation: false,
    approver_roles: [{ key: "ops", label: "Operations" }],
    primary_format: "pptx",
    primary_format_label: FORMAT_NAMES.pptx!,
  },
  {
    asset_key: "webinar",
    name: "Webinar",
    audience: null,
    gate: null,
    foundation: false,
    approver_roles: [],
    primary_format: null,
    primary_format_label: null,
  },
];

export function boardRow(id: string, name: string, overrides: Partial<BoardRow> = {}): BoardRow {
  return {
    solution_id: id,
    name,
    tier_key: "tier_big",
    tier_label: "Big launch",
    aha_solution_id: null,
    aha_reference: null,
    changed_in_last_import: false,
    last_import_at: null,
    ...overrides,
  };
}

/** Three solutions: the first changed in the last import, the third has no tier and so one planned asset. */
export const boardRows: BoardRow[] = [
  boardRow(launchSolution.id, "Alpha one", {
    aha_solution_id: "7000000000000000001",
    aha_reference: "ALPHA-1",
    changed_in_last_import: true,
    last_import_at: "2026-12-12T09:00:00Z",
  }),
  boardRow("solution-alpha-two", "Alpha two", {
    tier_key: "tier_small",
    tier_label: "Small launch",
    aha_reference: "ALPHA-2",
  }),
  boardRow("solution-beta-three", "Beta three", { tier_key: null, tier_label: null }),
];

/** Who can approve each asset. Nobody in the launch holds the Battlecard's approver role. */
export const boardCoverage: Coverage[] = [
  {
    asset_key: "brief",
    approver_roles: [{ key: "pmm", label: "Product marketing" }],
    covered: true,
  },
  {
    asset_key: "datasheet",
    approver_roles: [
      { key: "pmm", label: "Product marketing" },
      { key: "enablement", label: "Enablement" },
    ],
    covered: true,
  },
  {
    asset_key: "battlecard",
    approver_roles: [{ key: "ops", label: "Operations" }],
    covered: false,
  },
];

const [alphaOne, alphaTwo, betaThree] = boardRows.map((row) => row.solution_id) as [
  string,
  string,
  string,
];

/**
 * The launch fixture's board: a draft, one being drafted, one waiting and one the asset can't be drafted yet
 * (Alpha one); a failed draft, a draft and no cell at all for the Datasheet (Alpha two); and only the Brief,
 * still to draft (Beta three).
 */
export const launchBoard: Board = withCells(
  {
    columns: boardColumns,
    rows: boardRows,
    cells: [],
    summary: emptyReadiness,
    coverage: boardCoverage,
    by_tier: [],
    by_role: [],
  },
  [
    boardCell(alphaOne, "brief", "ready_for_review"),
    boardCell(alphaOne, "datasheet", "drafting"),
    boardCell(alphaOne, "battlecard", "to_draft"),
    boardCell(alphaOne, "webinar", "not_available"),
    boardCell(alphaTwo, "brief", "draft_failed"),
    boardCell(alphaTwo, "battlecard", "ready_for_review"),
    boardCell(alphaTwo, "webinar", "not_available"),
    boardCell(betaThree, "brief", "to_draft"),
  ],
);

/** A launch with no solutions. */
export const emptyBoard: Board = {
  columns: [],
  rows: [],
  cells: [],
  summary: emptyReadiness,
  coverage: [],
  by_tier: [],
  by_role: [],
};
