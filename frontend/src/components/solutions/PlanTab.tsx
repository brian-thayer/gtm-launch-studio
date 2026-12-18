import { useState, type FormEvent } from "react";
import {
  Ban,
  CheckCircle2,
  CircleDashed,
  Clock,
  Loader2,
  Sparkles,
  XCircle,
  type LucideIcon,
} from "lucide-react";
import type { Job, Plan, PlanItem, Solution } from "@/api/types";
import { useConfirmModelCalls } from "@/components/llm/ConfirmModelCalls";
import { ModelCallNote } from "@/components/llm/ModelCallNote";
import { StatusLabel } from "@/components/StatusLabel";
import { ErrorAlert, FieldLabel, PermissionNote } from "@/components/solutions/shared";
import { TierSelect } from "@/components/solutions/TierSelect";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useCatalog, useTiers } from "@/hooks/useCatalog";
import { isActive, useAssets, useGenerate, usePlan } from "@/hooks/useGeneration";
import { can, useMe } from "@/hooks/useMe";
import { useSetOptionalAsset, useSetTier } from "@/hooks/useSolutions";
import { couldNot, errorMessage } from "@/lib/errors";
import { plural } from "@/lib/text";
import { usableTier } from "@/lib/tiers";

const PLAN_STATUS: Record<
  PlanItem["status"],
  { label: string; icon: LucideIcon; variant: "secondary" | "outline" }
> = {
  plannable: { label: "Ready to draft", icon: CheckCircle2, variant: "secondary" },
  not_defined: { label: "Not defined yet", icon: CircleDashed, variant: "outline" },
  family_not_supported: { label: "Not supported yet", icon: Ban, variant: "outline" },
};

const JOB_STATUS: Record<Job["status"], { label: string; icon: LucideIcon; className?: string }> = {
  queued: { label: "Queued", icon: Clock },
  running: {
    label: "Running",
    icon: Loader2,
    className: "animate-spin motion-reduce:animate-none",
  },
  succeeded: { label: "Ready", icon: CheckCircle2 },
  failed: { label: "Failed", icon: XCircle },
};

function permissionNote(canWrite: boolean, canGenerate: boolean): string | null {
  if (canWrite && canGenerate) return null;
  const what =
    !canWrite && !canGenerate
      ? "change the tier, include optional assets or generate drafts"
      : canWrite
        ? "generate drafts"
        : "change the tier or include optional assets";
  return `You can read this plan but not ${what}. Contact your administrator to get access.`;
}

function progressText(jobs: Job[]): string {
  const ready = jobs.filter((job) => job.status === "succeeded").length;
  const failed = jobs.filter((job) => job.status === "failed").length;
  if (jobs.some(isActive)) return `Generating drafts... ${ready}/${jobs.length} ready`;
  return `${ready}/${jobs.length} drafts ready${failed ? `, ${failed} failed` : ""}`;
}

function TierSection({
  solution,
  canWrite,
  canGenerate,
  jobs,
  noPermissionId,
}: {
  solution: Solution;
  canWrite: boolean;
  canGenerate: boolean;
  jobs: Job[];
  noPermissionId: string | undefined;
}) {
  const { tiers, tierLabel } = useTiers();
  const catalog = useCatalog();
  const assets = useAssets(solution.id);
  const setTier = useSetTier(solution.id);
  const recommend = useGenerate(solution.id);
  const { ask, dialog: confirmDialog } = useConfirmModelCalls();
  const [choice, setChoice] = useState<string | null>(null);
  const value = choice ?? solution.tier_key ?? "";

  const deciderKey = catalog.data?.asset_types.find((asset) => asset.decides === "tier")?.key;
  const deciderJob = jobs.find((job) => job.asset_key === deciderKey);
  const recommendation = assets.data?.find(
    (asset) => asset.tier_recommendation,
  )?.tier_recommendation;
  const usable = usableTier(recommendation?.recommended_tier, solution.tier_key, tiers);

  // After a tier is set, the select shows it again: an unsaved pick must not outlive the saved tier.
  const setTierTo = (tierKey: string) =>
    setTier.mutate(tierKey, { onSuccess: () => setChoice(null) });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    setTierTo(value);
  };

  return (
    <section aria-labelledby="tier-heading" className="space-y-3">
      <h2 id="tier-heading" className="text-xl">
        Tier
      </h2>
      <form onSubmit={submit} className="flex flex-wrap items-end gap-3">
        <div className="w-64 space-y-1">
          <FieldLabel htmlFor="tier-select">Select a tier</FieldLabel>
          <TierSelect
            id="tier-select"
            value={value}
            onChange={setChoice}
            disabled={!canWrite}
            describedBy={canWrite ? "tier-help" : noPermissionId}
          />
        </div>
        <Button
          type="submit"
          disabled={!canWrite || setTier.isPending || !value || value === solution.tier_key}
          aria-describedby={canWrite ? undefined : noPermissionId}
        >
          {setTier.isPending ? "Setting tier..." : "Set tier"}
        </Button>
        <Button
          type="button"
          variant="outline"
          disabled={
            !canGenerate ||
            !deciderKey ||
            recommend.isPending ||
            (deciderJob !== undefined && isActive(deciderJob))
          }
          aria-describedby={canGenerate ? undefined : noPermissionId}
          // Asking again after an earlier job (done or failed) is a new draft, not the same one back.
          onClick={() =>
            deciderKey &&
            ask({
              title: "Recommend a tier with Claude?",
              confirmLabel: "Recommend a tier with Claude",
              calls: 1,
              run: () =>
                recommend.mutate({
                  assetKeys: [deciderKey],
                  regenerate: recommendation != null || deciderJob !== undefined,
                }),
            })
          }
        >
          {recommend.isPending ? "Recommending tier..." : "Recommend a tier"}
        </Button>
      </form>
      <p id="tier-help" className="text-xs text-muted-foreground">
        The tier decides which assets are planned. Setting it does not start any drafts.
      </p>
      {canGenerate && deciderKey && <ModelCallNote calls={1} />}
      {confirmDialog}
      {setTier.isError && <ErrorAlert>{errorMessage(setTier.error, "set tier")}</ErrorAlert>}
      {setTier.isSuccess && (
        <p role="status" className="text-sm">
          Tier set to {tierLabel(setTier.variables)}
        </p>
      )}
      {recommend.isError && (
        <ErrorAlert>{errorMessage(recommend.error, "recommend tier")}</ErrorAlert>
      )}
      {recommendation && (
        <div className="space-y-2 rounded-md border p-3">
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="secondary">
              <Sparkles aria-hidden />
              Recommended: {tierLabel(recommendation.recommended_tier)}
            </Badge>
            <span className="text-sm text-muted-foreground">
              Confidence: {recommendation.confidence}
            </span>
            {usable && (
              <Button
                size="sm"
                disabled={!canWrite || setTier.isPending}
                aria-describedby={canWrite ? undefined : noPermissionId}
                onClick={() => setTierTo(usable)}
              >
                Use {tierLabel(usable)}
              </Button>
            )}
          </div>
          <p className="text-sm">{recommendation.summary.text}</p>
        </div>
      )}
    </section>
  );
}

function JobCell({
  job,
  plannable,
  canGenerate,
  retrying,
  onRetry,
  assetName,
  noPermissionId,
}: {
  job: Job | undefined;
  plannable: boolean;
  canGenerate: boolean;
  retrying: boolean;
  onRetry: () => void;
  assetName: string;
  noPermissionId: string | undefined;
}) {
  if (!job) return <span>{plannable ? "Not started" : "(None)"}</span>;
  const { label, icon, className } = JOB_STATUS[job.status];
  return (
    <div className="space-y-1">
      <StatusLabel label={label} icon={icon} className={className} />
      {job.status === "failed" && (
        <>
          <p className="text-sm whitespace-normal text-destructive">
            {couldNot("write the draft", job.error)}
          </p>
          <Button
            size="sm"
            variant="outline"
            disabled={!canGenerate || retrying}
            aria-label={`Retry draft for ${assetName}`}
            aria-describedby={canGenerate ? undefined : noPermissionId}
            onClick={onRetry}
          >
            Retry draft
          </Button>
          {canGenerate && <ModelCallNote calls={1} />}
        </>
      )}
    </div>
  );
}

/**
 * One switch per optional asset the tier lists: on when it is in the plan (the person opted in), off while it
 * is "available later". The API says which assets are optional and why each is planned; this only shows them.
 * Flipping a switch changes the plan and starts no drafts.
 */
function OptionalAssets({
  plan,
  solutionId,
  canWrite,
  noPermissionId,
}: {
  plan: Plan;
  solutionId: string;
  canWrite: boolean;
  noPermissionId: string | undefined;
}) {
  const setOptional = useSetOptionalAsset(solutionId);
  const entries = [
    ...plan.items
      .filter((item) => item.origin === "opt_in")
      .map((item) => ({ key: item.asset_key, name: item.name, on: true, why: null })),
    ...plan.available_later
      .filter((later) => later.optional)
      .map((later) => ({ key: later.asset_key, name: later.name, on: false, why: later.why })),
  ].sort((a, b) => a.name.localeCompare(b.name));
  if (entries.length === 0) return null;

  const changed = entries.find((entry) => entry.key === setOptional.variables?.assetKey);
  return (
    <div role="group" aria-labelledby="optional-heading" className="space-y-3">
      <h3 id="optional-heading" className="text-base font-medium">
        Optional assets
      </h3>
      <p id="optional-help" className="text-sm text-muted-foreground">
        An optional asset is planned only when you include it. Including one does not start any
        drafts.
      </p>
      <ul className="space-y-3">
        {entries.map((entry) => {
          const switchId = `optional-${entry.key}`;
          const whyId = `${switchId}-why`;
          const describedBy = [entry.why ? whyId : null, canWrite ? null : noPermissionId]
            .filter(Boolean)
            .join(" ");
          return (
            <li key={entry.key} className="flex items-start gap-3">
              <Switch
                id={switchId}
                checked={entry.on}
                disabled={!canWrite || setOptional.isPending}
                aria-describedby={describedBy || undefined}
                onCheckedChange={(optedIn) => setOptional.mutate({ assetKey: entry.key, optedIn })}
              />
              <div className="space-y-0.5">
                <label htmlFor={switchId} className="text-sm font-medium">
                  Include {entry.name}
                </label>
                {entry.why && (
                  <p id={whyId} className="text-sm text-muted-foreground">
                    {entry.why}
                  </p>
                )}
              </div>
            </li>
          );
        })}
      </ul>
      {setOptional.isError && (
        <ErrorAlert>{errorMessage(setOptional.error, "change optional assets")}</ErrorAlert>
      )}
      {setOptional.isSuccess && changed && (
        <p role="status" className="text-sm">
          {changed.name} {setOptional.variables.optedIn ? "included" : "removed from the plan"}
        </p>
      )}
    </div>
  );
}

/**
 * The tier, the assets it plans and the Generate action, with the progress of the drafting jobs. `jobs` come
 * from the page (they poll while any is queued or running, whichever tab is open). Nothing here decides what
 * is planned or ready: it shows what the API returned.
 */
export function PlanTab({ solution, jobs }: { solution: Solution; jobs: Job[] | undefined }) {
  const { data: me } = useMe();
  const plan = usePlan(solution.id);
  const generate = useGenerate(solution.id);
  const { ask, dialog: confirmDialog } = useConfirmModelCalls();
  const canWrite = can(me, "context:write");
  const canGenerate = can(me, "asset:generate");
  const note = permissionNote(canWrite, canGenerate);
  const noPermissionId = note ? "plan-permission" : undefined;

  // Jobs of assets the current plan doesn't list (from an earlier tier) don't count toward its progress.
  const planned = plan.data ? new Set(plan.data.items.map((item) => item.asset_key)) : null;
  const relevant = (jobs ?? []).filter((job) => !planned || planned.has(job.asset_key));
  const jobByAsset = new Map(relevant.map((job) => [job.asset_key, job]));
  const busy = generate.isPending || relevant.some(isActive);

  // "Generate drafts" writes only the assets that have no draft yet. When the API answers with no jobs, say so.
  // The line is true only for the plan it was asked about, only while nothing runs and only until another
  // request answers: a new tier, an included optional asset or a retry make it stale. So it is tied to a
  // signature of the plan as the API sent it (the tier and each item's key and status) and to the latest answer.
  const planSignature = plan.data
    ? [
        solution.tier_key,
        ...plan.data.items.map((item) => `${item.asset_key}:${item.status}`),
      ].join("|")
    : null;
  const [nothingNewFor, setNothingNewFor] = useState<string | null>(null);
  const nothingNew =
    !busy &&
    nothingNewFor !== null &&
    nothingNewFor === planSignature &&
    generate.isSuccess &&
    generate.data.jobs.length === 0;

  // Only what the card names. Whatever else the backend refuses (no context, nothing to draft) comes back as
  // its own reason in the alert under the button.
  // The plan's own count of what a plain Generate drafts (planned assets with no draft yet): each is one call.
  const toDraft = plan.data?.to_draft ?? null;
  const blockedReason = !canGenerate
    ? "You don't have permission to generate drafts."
    : !solution.tier_key
      ? "Set a tier to plan drafts."
      : null;

  return (
    <div className="space-y-8">
      {note && <PermissionNote id="plan-permission">{note}</PermissionNote>}
      <TierSection
        solution={solution}
        canWrite={canWrite}
        canGenerate={canGenerate}
        jobs={relevant}
        noPermissionId={noPermissionId}
      />

      <section aria-labelledby="plan-heading" className="space-y-4">
        <h2 id="plan-heading" className="text-xl">
          Planned assets
        </h2>
        {plan.isPending && <p role="status">Loading plan...</p>}
        {plan.isError && <ErrorAlert>{errorMessage(plan.error, "load plan")}</ErrorAlert>}
        {plan.data && (
          <>
            {!plan.data.tier_key && (
              <p className="text-sm text-muted-foreground">
                No tier is set, so only the asset that recommends a tier is planned.
              </p>
            )}
            <Table aria-label="Planned assets">
              <TableHeader>
                <TableRow>
                  <TableHead>Asset</TableHead>
                  <TableHead>Audience</TableHead>
                  <TableHead>Deliverable</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Draft</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {plan.data.items.map((item) => {
                  const { label, icon: StatusIcon, variant } = PLAN_STATUS[item.status];
                  return (
                    <TableRow key={item.asset_key}>
                      <TableCell className="align-top font-medium whitespace-normal">
                        {item.name}
                        {item.foundation && (
                          <Badge variant="outline" className="ml-2">
                            Foundation
                          </Badge>
                        )}
                        {item.reason && (
                          <p className="text-sm font-normal text-muted-foreground">{item.reason}</p>
                        )}
                      </TableCell>
                      <TableCell className="align-top capitalize">
                        {item.audience ?? "(None)"}
                      </TableCell>
                      <TableCell className="align-top whitespace-normal">
                        {item.primary_format_label ?? "(None)"}
                      </TableCell>
                      <TableCell className="align-top">
                        <Badge variant={variant}>
                          <StatusIcon aria-hidden />
                          {label}
                        </Badge>
                      </TableCell>
                      <TableCell className="align-top whitespace-normal">
                        <JobCell
                          job={jobByAsset.get(item.asset_key)}
                          plannable={item.status === "plannable"}
                          canGenerate={canGenerate}
                          retrying={generate.isPending}
                          assetName={item.name}
                          noPermissionId={noPermissionId}
                          onRetry={() =>
                            ask({
                              title: `Write the ${item.name} draft again with Claude?`,
                              confirmLabel: "Retry with Claude",
                              calls: 1,
                              run: () =>
                                generate.mutate({ assetKeys: [item.asset_key], regenerate: true }),
                            })
                          }
                        />
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
            <OptionalAssets
              plan={plan.data}
              solutionId={solution.id}
              canWrite={canWrite}
              noPermissionId={noPermissionId}
            />
            {plan.data.available_later.some((asset) => !asset.optional) && (
              <p className="text-sm text-muted-foreground">
                Also available later:{" "}
                {plan.data.available_later
                  .filter((asset) => !asset.optional)
                  .map((asset) => asset.name)
                  .join(", ")}
              </p>
            )}
          </>
        )}

        <div className="space-y-2">
          <Button
            disabled={blockedReason !== null || busy}
            aria-describedby="generate-help"
            onClick={() =>
              ask({
                title:
                  toDraft === null
                    ? "Draft the planned assets with Claude?"
                    : `Draft ${plural(toDraft, "asset")} with Claude?`,
                confirmLabel:
                  toDraft === null
                    ? "Draft with Claude"
                    : `Draft ${plural(toDraft, "asset")} with Claude`,
                calls: toDraft,
                run: () =>
                  generate.mutate(
                    {},
                    {
                      onSuccess: (queued) =>
                        setNothingNewFor(queued.jobs.length === 0 ? planSignature : null),
                    },
                  ),
              })
            }
          >
            {busy ? "Generating drafts..." : "Generate drafts"}
          </Button>
          <p id="generate-help" className="text-sm text-muted-foreground">
            {blockedReason ??
              "Drafts are written from this solution's context, for the assets that have none yet. To write a draft again, regenerate it from the Drafts tab. Check each one before you use it."}
          </p>
          {blockedReason === null && <ModelCallNote calls={toDraft} />}
          {generate.isError && (
            <ErrorAlert>{errorMessage(generate.error, "generate drafts")}</ErrorAlert>
          )}
          <p role="status" className="text-sm">
            {nothingNew
              ? "Every asset in this plan that can be drafted already has a draft. To write one again, open it in the Drafts tab and select Regenerate draft."
              : relevant.length > 0
                ? progressText(relevant)
                : ""}
          </p>
        </div>
      </section>
      {confirmDialog}
    </div>
  );
}
