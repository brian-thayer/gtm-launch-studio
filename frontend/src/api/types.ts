/**
 * Short names for the generated schema types. These are aliases, not hand-written shapes: when the API
 * changes, `npm run gen:api` changes them, and the compiler points at every place that has to follow.
 */
import type { components } from "./schema";

type Schemas = components["schemas"];

export type ActivityEvent = Schemas["ActivityEvent"];
export type ActivityPage = Schemas["ActivityPage"];
export type AhaColumn = Schemas["ColumnResponse"];
export type AhaImportRequest = Schemas["ImportRequest"];
export type AhaImportResult = Schemas["ImportResponse"];
export type AhaPreview = Schemas["PreviewResponse"];
export type AhaSheet = Schemas["SheetResponse"];
export type FactChange = Schemas["FactChangeResponse"];
export type FactCounts = Schemas["FactCountsResponse"];
export type ImportRecord = Schemas["ImportRecordResponse"];
export type LaunchImportRequest = Schemas["LaunchImportBody"];
export type LaunchImportResult = Schemas["LaunchImportResponse"];
export type LaunchPreview = Schemas["LaunchPreviewResponse"];
export type LaunchPreviewGroup = Schemas["LaunchGroupResponse"];
export type LaunchPreviewRow = Schemas["LaunchRowResponse"];
export type SolutionChanges = Schemas["SolutionChangesResponse"];
export type AssetDetail = Schemas["AssetDetailResponse"];
export type AssetRef = Schemas["AssetRefOut"];
export type AssetSummary = Schemas["AssetSummaryResponse"];
export type AssetTypeResponse = Schemas["AssetTypeResponse"];
export type AuthOptions = Schemas["AuthOptions"];
export type Board = Schemas["BoardResponse"];
export type BoardCell = Schemas["BoardCellResponse"];
export type BoardColumn = Schemas["BoardColumnResponse"];
export type BoardRow = Schemas["BoardRowResponse"];
export type TierSummary = Schemas["TierSummaryResponse"];
export type RoleSummary = Schemas["RoleSummaryResponse"];
export type CellStatus = Schemas["CellStatus"];
export type Coverage = Schemas["CoverageResponse"];
export type Brand = Schemas["Brand"];
export type Branding = Schemas["BrandingResponse"];
export type CatalogResponse = Schemas["CatalogResponse"];
export type DevUserOption = Schemas["DevUserOption"];
export type DocumentUpload = Schemas["DocumentResponse"];
export type Fact = Schemas["FactResponse"];
export type Freshness = Schemas["FreshnessResponse"];
export type FreshnessAction = Schemas["FreshnessActionResponse"];
export type FreshnessChange = Schemas["FreshnessFactChangeResponse"];
export type FreshnessSummary = Schemas["FreshnessSummaryResponse"];
export type ImpactAsset = Schemas["ImpactAssetResponse"];
export type Issue = Schemas["Issue"];
export type Job = Schemas["JobResponse"];
export type Launch = Schemas["LaunchResponse"];
export type LaunchAlias = Schemas["AliasResponse"];
export type LaunchCreated = Schemas["LaunchCreated"];
export type LaunchDetail = Schemas["LaunchDetailResponse"];
export type LaunchGenerateRequest = Schemas["LaunchGenerateRequest"];
export type LaunchGenerateResult = Schemas["LaunchGenerateResponse"];
export type LaunchListItem = Schemas["LaunchListItemResponse"];
export type LaunchMember = Schemas["MemberResponse"];
export type LlmStatus = Schemas["LlmStatusResponse"];
export type MatrixResponse = Schemas["MatrixResponse"];
export type Me = Schemas["Me"];
export type NameWarning = Schemas["NameWarningResponse"];
export type PackSummary = Schemas["PackSummaryResponse"];
export type Permission = Schemas["Permission"];
export type Plan = Schemas["PlanResponse"];
export type PlanItem = Schemas["PlanItemResponse"];
export type Readiness = Schemas["ReadinessResponse"];
export type ReloadResponse = Schemas["ReloadResponse"];
export type ReviewDecision = Schemas["Decision"];
/** What the review route accepts: keeping a draft as it is (S37) has its own route, so it is not one. */
export type ReviewAction = Exclude<ReviewDecision, "keep_current">;
export type ReviewEntry = Schemas["ReviewEntryResponse"];
export type ReviewResult = Schemas["ReviewResultResponse"];
export type ReviewState = Schemas["ReviewState"];
export type RoleInfo = Schemas["RoleInfo"];
export type RoleRef = Schemas["RoleRefResponse"];
/** How out of date a draft is: the API's word for a stale draft, never computed here. */
export type Severity = ImpactAsset["severity"];
export type SkippedSolution = Schemas["SkippedSolutionResponse"];
export type SolutionImpact = Schemas["SolutionImpactResponse"];
export type Solution = Schemas["SolutionResponse"];
export type Source = Schemas["SourceResponse"];
export type StatusCount = Schemas["StatusCountResponse"];
export type TierOut = Schemas["TierOut"];
export type TierRecommendation = Schemas["TierRecommendation"];
export type UserEntry = Schemas["UserResponse"];
export type WrittenBy = Schemas["WrittenByResponse"];
