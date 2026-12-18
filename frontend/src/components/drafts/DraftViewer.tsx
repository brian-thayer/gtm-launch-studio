import { useEffect, useState, type ReactNode } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  Copy,
  Download,
  FileWarning,
  FlaskConical,
  MessageSquareMore,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  type LucideIcon,
} from "lucide-react";
import type { AssetDetail, AssetSummary, Fact, Job, Solution, WrittenBy } from "@/api/types";
import { FreshnessPanel } from "@/components/drafts/FreshnessPanel";
import { ReviewPanel } from "@/components/drafts/ReviewPanel";
import { TierRecommendationPanel } from "@/components/drafts/TierRecommendationPanel";
import { CompareVersions } from "@/components/drafts/VersionCompare";
import { ModelCallNote } from "@/components/llm/ModelCallNote";
import { useConfirmModelCalls } from "@/components/llm/ConfirmModelCalls";
import { Markdown } from "@/components/Markdown";
import { ErrorAlert, PermissionNote } from "@/components/solutions/shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useTiers } from "@/hooks/useCatalog";
import { isActive, useAsset, useDownloadDraft, useGenerate } from "@/hooks/useGeneration";
import { can, useMe } from "@/hooks/useMe";
import { useFacts } from "@/hooks/useSolutions";
import { readChecks, type BrandFinding } from "@/lib/checks";
import { couldNot, errorMessage } from "@/lib/errors";
import { freshnessBadge } from "@/lib/freshness";
import { formatDateTime, formatDay } from "@/lib/time";

const NO_GENERATE_PERMISSION =
  "You can read this draft but not regenerate it. Contact your administrator to get access.";

// The backend's brand rule names, said in words.
const BRAND_RULE: Record<string, string> = {
  banned_external: "Not allowed in an external asset",
  avoid: "Term to avoid",
  product_name: "Product name spelling",
};

const STRUCTURE_RULE: Record<string, string> = {
  slide_without_message: "Slide title is a label, not a message",
  comparison_without_competitor_fact: "Comparison cites no competitor fact",
};

const COPIED_MS = 4000;

const plural = (count: number, word: string) => `${count} ${word}${count === 1 ? "" : "s"}`;

const capitalise = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

/**
 * Who wrote this version (S46e): the mock's placeholder text, or a named model. An icon and words, so a mock
 * draft is never taken for a real one. The API says which; null (no model call was logged) shows nothing.
 */
function WrittenByBadge({ writtenBy }: { writtenBy: WrittenBy }) {
  return writtenBy.kind === "mock" ? (
    <Badge variant="outline">
      <FlaskConical aria-hidden />
      Mock draft: placeholder text, not written by a model
    </Badge>
  ) : (
    <Badge variant="outline">
      <Sparkles aria-hidden />
      Written by {writtenBy.label}
    </Badge>
  );
}

/** A check result: text with an icon, never colour alone. */
function CheckBadge({ ok, children }: { ok: boolean; children: ReactNode }) {
  const Icon: LucideIcon = ok ? CheckCircle2 : AlertTriangle;
  return (
    <Badge variant={ok ? "secondary" : "outline"}>
      <Icon aria-hidden />
      {children}
    </Badge>
  );
}

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="space-y-2">
      <h4 id={id} className="font-medium">
        {title}
      </h4>
      {children}
    </section>
  );
}

function Finding({ finding, severity }: { finding: BrandFinding; severity: string }) {
  return (
    <li className="space-y-0.5">
      <p>
        <q className="font-medium">{finding.matched}</q> ({severity}
        {BRAND_RULE[finding.rule] ? `, ${BRAND_RULE[finding.rule]?.toLowerCase()}` : ""})
      </p>
      {finding.suggestion && (
        <p className="text-muted-foreground">Suggestion: {capitalise(finding.suggestion)}</p>
      )}
    </li>
  );
}

function ChecksSection({ id, checks }: { id: string; checks: AssetDetail["checks"] }) {
  const { grounding, brand, structure } = readChecks(checks);
  const problems = grounding.unknownIds.length + grounding.uncitedClaims.length;
  const brandCount = brand.hard.length + brand.soft.length;
  const structureCount = structure?.findings.length ?? 0;
  return (
    <Section id={id} title="Checks">
      <div className="flex flex-wrap gap-2">
        <CheckBadge ok={grounding.ok}>
          {grounding.ok
            ? "Grounding: OK"
            : problems > 0
              ? `Grounding: ${plural(problems, "problem")}`
              : "Grounding: not checked"}
        </CheckBadge>
        <CheckBadge ok={brand.ok}>
          {brandCount > 0
            ? `Brand: ${brand.hard.length} hard, ${brand.soft.length} soft`
            : brand.ok
              ? "Brand: OK"
              : "Brand: not checked"}
        </CheckBadge>
        {structure && (
          <CheckBadge ok={structure.ok}>
            {structure.ok ? "Structure: OK" : `Structure: ${plural(structureCount, "problem")}`}
          </CheckBadge>
        )}
      </div>
      {problems > 0 && (
        <ul aria-label="Grounding problems" className="list-disc space-y-1 pl-5 text-sm">
          {grounding.unknownIds.map((item, index) => (
            <li key={`unknown-${index}`}>
              Cites <code className="font-mono text-xs">{item.fact_id}</code>, which is not in the
              context this draft was written from: <q>{item.claim}</q>
            </li>
          ))}
          {grounding.uncitedClaims.map((item, index) => (
            <li key={`uncited-${index}`}>
              Cites no facts: <q>{item.claim}</q>
            </li>
          ))}
        </ul>
      )}
      {brandCount > 0 && (
        <ul aria-label="Brand findings" className="list-disc space-y-1 pl-5 text-sm">
          {brand.hard.map((finding, index) => (
            <Finding key={`hard-${index}`} finding={finding} severity="hard" />
          ))}
          {brand.soft.map((finding, index) => (
            <Finding key={`soft-${index}`} finding={finding} severity="soft" />
          ))}
        </ul>
      )}
      {structureCount > 0 && (
        <ul aria-label="Structure problems" className="list-disc space-y-1 pl-5 text-sm">
          {structure?.findings.map((item, index) => (
            <li key={`structure-${index}`}>
              {STRUCTURE_RULE[item.rule] ?? "Structure problem"}: <q>{item.claim}</q>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}

/**
 * Every fact ID the draft cites: the ones in its manifest (they were in its snapshot), then the ones the
 * grounding check found nowhere. Each is shown with its label and value from the solution's current facts.
 */
function CitationsSection({
  id,
  detail,
  facts,
}: {
  id: string;
  detail: AssetDetail;
  facts: Fact[] | undefined;
}) {
  const known = detail.manifest.map(([factId]) => factId).filter(Boolean) as string[];
  const unknown = [
    ...new Set(readChecks(detail.checks).grounding.unknownIds.map((item) => item.fact_id)),
  ];
  const byId = new Map((facts ?? []).map((fact) => [fact.id, fact]));

  return (
    <Section id={id} title="Citations">
      {known.length + unknown.length === 0 ? (
        <p className="text-sm text-muted-foreground">This draft cites no facts.</p>
      ) : (
        <ul className="divide-y rounded-md border text-sm">
          {known.map((factId) => {
            const fact = byId.get(factId);
            return (
              <li key={factId} className="space-y-1 p-3">
                <code className="font-mono text-xs">{factId}</code>
                {fact ? (
                  <>
                    <p className="font-medium">
                      {fact.label}{" "}
                      <span className="font-normal text-muted-foreground">
                        from {fact.source.label}
                      </span>
                    </p>
                    <p className="line-clamp-3 text-muted-foreground">{fact.value}</p>
                  </>
                ) : (
                  facts && (
                    <p className="text-muted-foreground">No longer in this solution's context</p>
                  )
                )}
              </li>
            );
          })}
          {unknown.map((factId) => (
            <li key={`unknown-${factId}`} className="space-y-1 p-3">
              <code className="font-mono text-xs">{factId}</code>
              <p className="flex items-center gap-1.5 font-medium">
                <FileWarning aria-hidden className="size-4 shrink-0" />
                Unknown fact: not in the context this draft was written from
              </p>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}

// The server can be too busy to make these right now (only a few PDFs print at once, so it answers 503). They
// are fetched first, so a refusal shows in the page. Every other format is a plain link.
const FETCHED_FIRST = new Set(["pdf"]);

const renderUrl = (versionId: string, format: string) =>
  `/api/drafts/${versionId}/render?format=${format}`;

/**
 * What the asset is meant to be, and how to get it (S46b). The main file is the first action, named in full
 * ("Download PowerPoint (.pptx)"); the other formats the server can render now are in "More formats". The
 * names are the API's (`primary_format_label`, `format_labels`): this keeps no list of file types. A main
 * format with no renderer yet shows its name and "Not available yet" and has no button. `onFetch` is called for
 * a format in `FETCHED_FIRST`.
 */
function Downloads({
  asset,
  versionId,
  fetching,
  onFetch,
}: {
  asset: AssetSummary;
  versionId: string;
  fetching: boolean;
  onFetch: (format: string) => void;
}) {
  const { primary_format: primary, primary_format_label: label, format_labels: labels } = asset;
  const available = primary !== null && asset.renderable_formats.includes(primary);
  const others = asset.renderable_formats.filter((format) => format !== primary);
  const labelOf = (format: string) => labels[format] ?? format;

  return (
    <>
      {primary !== null && available && FETCHED_FIRST.has(primary) && (
        <Button disabled={fetching} onClick={() => onFetch(primary)}>
          <Download aria-hidden />
          Download {label ?? labelOf(primary)}
        </Button>
      )}
      {primary !== null && available && !FETCHED_FIRST.has(primary) && (
        <Button asChild>
          <a href={renderUrl(versionId, primary)} download>
            <Download aria-hidden />
            Download {label ?? labelOf(primary)}
          </a>
        </Button>
      )}
      {primary !== null && !available && (
        <span className="self-center text-sm text-muted-foreground">
          {label ?? labelOf(primary)}: Not available yet
        </span>
      )}
      {others.length > 0 && (
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="outline">
              More formats
              <ChevronDown aria-hidden />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start">
            {others.map((format) =>
              FETCHED_FIRST.has(format) ? (
                <DropdownMenuItem key={format} disabled={fetching} onSelect={() => onFetch(format)}>
                  {labelOf(format)}
                </DropdownMenuItem>
              ) : (
                <DropdownMenuItem key={format} asChild>
                  <a href={renderUrl(versionId, format)} download>
                    {labelOf(format)}
                  </a>
                </DropdownMenuItem>
              ),
            )}
          </DropdownMenuContent>
        </DropdownMenu>
      )}
    </>
  );
}

/**
 * The one persistent note at the top of a draft, from the API's `review_state`: "Draft, not approved" until
 * someone approves this version, "Changes requested by {name}" after they ask for changes, and "Approved by
 * {name}, {date}" only for an approved version. An approval belongs to one version, so a new draft starts
 * again as not approved.
 */
function ReviewBanner({ asset }: { asset: AssetSummary }) {
  const by = asset.reviewed_by?.display_name;
  if (asset.review_state === "approved") {
    return (
      <div
        role="note"
        className="flex items-center gap-2 rounded-md border border-success bg-success/15 p-3 text-sm"
      >
        <ShieldCheck aria-hidden className="size-4 shrink-0" />
        <span>
          <strong>
            Approved{by ? ` by ${by}` : ""}
            {asset.reviewed_at ? `, ${formatDay(asset.reviewed_at)}` : ""}
          </strong>
          . This version only: a new draft starts again as not approved.
        </span>
      </div>
    );
  }
  const changes = asset.review_state === "changes_requested";
  const Icon = changes ? MessageSquareMore : AlertTriangle;
  return (
    <div
      role="note"
      className="flex items-center gap-2 rounded-md border border-warning bg-warning/15 p-3 text-sm"
    >
      <Icon aria-hidden className="size-4 shrink-0" />
      <span>
        {changes ? (
          <>
            <strong>Changes requested{by ? ` by ${by}` : ""}</strong>. Regenerate the draft to write
            a new version with their comment.
          </>
        ) : (
          <>
            <strong>Draft, not approved</strong>. Check its citations and checks before you use it.
          </>
        )}
      </span>
    </div>
  );
}

/**
 * One asset's latest draft: its review banner, the Markdown, its checks, missing inputs and citations, and the
 * review panel (approve, request changes, reopen, and the history). Regenerate is an explicit user action (it
 * queues a new version); a decision starts nothing. `job` is the asset's newest job from the page's polling list.
 */
export function DraftViewer({
  solution,
  assetKey,
  job,
}: {
  solution: Solution;
  assetKey: string;
  job: Job | undefined;
}) {
  const { data: me } = useMe();
  const asset = useAsset(solution.id, assetKey);
  const facts = useFacts(solution.id);
  const generate = useGenerate(solution.id);
  const { ask, dialog: confirmDialog } = useConfirmModelCalls();
  const download = useDownloadDraft();
  const { tierLabel } = useTiers();
  const [copied, setCopied] = useState<"copied" | "failed" | null>(null);
  const canGenerate = can(me, "asset:generate");
  const drafting = job !== undefined && isActive(job);
  const ids = (part: string) => `draft-${assetKey}-${part}`;

  // "Copied to clipboard" clears after a moment, so a second copy is announced again.
  useEffect(() => {
    if (copied !== "copied") return;
    const timer = setTimeout(() => setCopied(null), COPIED_MS);
    return () => clearTimeout(timer);
  }, [copied]);

  if (asset.isPending) return <p role="status">Loading draft...</p>;
  if (asset.isError) return <ErrorAlert>{errorMessage(asset.error, "load draft")}</ErrorAlert>;

  const detail = asset.data;
  const { latest } = detail.asset;
  const badge = freshnessBadge(latest.freshness);
  // The main file exists as a download: only then does the note say it is built from this text.
  const mainFileReady =
    detail.asset.primary_format !== null &&
    detail.asset.primary_format_label !== null &&
    detail.asset.renderable_formats.includes(detail.asset.primary_format);
  // Writing a new version is one model call: in real mode the person is asked first (S46e).
  const regenerate = (title: string, confirmLabel: string) =>
    ask({
      title,
      confirmLabel,
      calls: 1,
      run: () => generate.mutate({ assetKeys: [assetKey], regenerate: true }),
    });
  // `navigator.clipboard` is missing outside a secure context (plain HTTP on a hosted address).
  const copy = () => {
    setCopied(null);
    const written = navigator.clipboard?.writeText(detail.rendered_md);
    if (!written) {
      setCopied("failed");
      return;
    }
    written.then(
      () => setCopied("copied"),
      () => setCopied("failed"),
    );
  };

  return (
    <article aria-labelledby={ids("heading")} className="space-y-6">
      <ReviewBanner asset={detail.asset} />

      <div className="space-y-2">
        <h3 id={ids("heading")} className="text-lg">
          {detail.asset.name}
        </h3>
        <div className="flex flex-wrap items-center gap-2 text-sm">
          {detail.asset.primary_format_label && (
            <Badge variant="secondary">Deliverable: {detail.asset.primary_format_label}</Badge>
          )}
          <Badge variant="outline">
            {latest.tier_key ? `Tier: ${tierLabel(latest.tier_key)}` : "No tier"}
          </Badge>
          <Badge variant="outline">Version {latest.version}</Badge>
          {latest.written_by && <WrittenByBadge writtenBy={latest.written_by} />}
          {badge && (
            <Badge variant="outline">
              <RefreshCw aria-hidden />
              {badge}
            </Badge>
          )}
          <span className="text-muted-foreground">
            Last updated{" "}
            <time dateTime={latest.created_at}>{formatDateTime(latest.created_at)}</time>
          </span>
        </div>
      </div>

      <div className="space-y-2">
        <div className="flex flex-wrap gap-2">
          <Button
            variant="outline"
            disabled={!canGenerate || generate.isPending || drafting}
            aria-describedby={canGenerate ? undefined : ids("permission")}
            onClick={() =>
              regenerate("Write this draft again with Claude?", "Regenerate with Claude")
            }
          >
            <RefreshCw aria-hidden />
            {generate.isPending || drafting ? "Regenerating draft..." : "Regenerate draft"}
          </Button>
          <Button variant="outline" onClick={copy}>
            <Copy aria-hidden />
            Copy
          </Button>
          <Downloads
            asset={detail.asset}
            versionId={latest.id}
            fetching={download.isPending}
            onFetch={(format) => download.mutate({ versionId: latest.id, format })}
          />
        </div>
        {!canGenerate && (
          <PermissionNote id={ids("permission")}>{NO_GENERATE_PERMISSION}</PermissionNote>
        )}
        {canGenerate && <ModelCallNote calls={1} />}
        <p role="status" className="text-sm">
          {copied === "copied" ? "Copied to clipboard" : ""}
        </p>
        <p role="status" className="text-sm">
          {drafting ? "Writing a new version. This may take a few minutes." : ""}
        </p>
        <p role="status" className="text-sm">
          {download.isPending
            ? `Preparing ${download.variables.format.toUpperCase()}. This may take a moment.`
            : ""}
        </p>
        {copied === "failed" && <ErrorAlert>{couldNot("copy to clipboard")}</ErrorAlert>}
        {download.isError && (
          <ErrorAlert>
            {errorMessage(download.error, `download ${download.variables.format.toUpperCase()}`)}
          </ErrorAlert>
        )}
        {generate.isError && (
          <ErrorAlert>{errorMessage(generate.error, "regenerate draft")}</ErrorAlert>
        )}
        {job?.status === "failed" && (
          <ErrorAlert>{couldNot("write a new version", job.error)}</ErrorAlert>
        )}
      </div>

      <FreshnessPanel
        key={`freshness-${latest.id}`}
        solution={solution}
        asset={detail.asset}
        drafting={drafting}
        updating={generate.isPending}
        onUpdate={() => regenerate("Update this draft with Claude?", "Update with Claude")}
        idPrefix={`draft-${assetKey}`}
      />

      <ReviewPanel
        key={latest.id}
        solutionId={solution.id}
        asset={detail.asset}
        drafting={drafting}
        idPrefix={`draft-${assetKey}`}
      />

      {detail.asset.tier_recommendation && (
        <TierRecommendationPanel
          solution={solution}
          recommendation={detail.asset.tier_recommendation}
        />
      )}

      <Section id={ids("content")} title="Draft">
        <p className="text-sm text-muted-foreground">
          This is the working text.{" "}
          {mainFileReady
            ? `The ${detail.asset.primary_format_label} file is built from this version.`
            : "Any file you download is built from this version."}
        </p>
        <div className="rounded-md border p-4">
          <Markdown>{detail.rendered_md}</Markdown>
        </div>
      </Section>

      <ChecksSection id={ids("checks")} checks={detail.checks} />

      <Section id={ids("missing")} title="Missing inputs">
        {detail.missing_inputs.length === 0 ? (
          <p className="text-sm text-muted-foreground">No missing inputs</p>
        ) : (
          <ul className="list-disc space-y-1 pl-5 text-sm">
            {detail.missing_inputs.map((input, index) => (
              <li key={index}>{input}</li>
            ))}
          </ul>
        )}
      </Section>

      <CitationsSection id={ids("citations")} detail={detail} facts={facts.data} />

      {detail.older_versions.length > 0 && detail.asset.renderable_formats.includes("md") && (
        <CompareVersions key={`compare-${latest.id}`} detail={detail} headingId={ids("compare")} />
      )}
      {confirmDialog}
    </article>
  );
}
