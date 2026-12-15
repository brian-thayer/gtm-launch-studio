import type { ReactNode } from "react";
import { Link } from "@tanstack/react-router";
import { BookOpen, History, Rocket, TriangleAlert, type LucideIcon } from "lucide-react";
import type { LaunchListItem } from "@/api/types";
import { BrandIcon, EmptyState, PageHeader } from "@/components/brand";
import { ImportWizard, ImportWizardButton } from "@/components/imports/ImportWizard";
import { CreateLaunchButton, CreateLaunchDialog } from "@/components/launches/CreateLaunchDialog";
import { NameWarnings } from "@/components/launches/NameWarnings";
import { ReadinessBar } from "@/components/launches/ReadinessBar";
import { ErrorAlert, PermissionNote } from "@/components/solutions/shared";
import { StatusLabel } from "@/components/StatusLabel";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useHealth } from "@/hooks/useHealth";
import { useLaunch, useLaunches } from "@/hooks/useLaunches";
import { can, useMe } from "@/hooks/useMe";
import { useSolutions } from "@/hooks/useSolutions";
import { CELL_STATUS } from "@/lib/board";
import { errorMessage } from "@/lib/errors";
import { plural } from "@/lib/text";
import { formatDate } from "@/lib/time";

function ApiStatusBadge() {
  const { isPending, isError } = useHealth();
  if (isPending) {
    return (
      <Badge role="status" variant="outline">
        API: checking
      </Badge>
    );
  }
  if (isError) {
    return (
      <Badge role="status" variant="destructive">
        API: not available
      </Badge>
    );
  }
  return (
    <Badge role="status" variant="secondary">
      API: OK
    </Badge>
  );
}

function AreaCard({
  slot,
  fallback,
  title,
  description,
  link,
}: {
  slot: string;
  fallback: LucideIcon;
  title: string;
  description: string;
  link: ReactNode;
}) {
  return (
    <Card className="gap-4 py-4">
      <CardHeader className="flex-row items-center gap-3">
        <BrandIcon slot={slot} fallback={fallback} className="size-10" />
        <div className="space-y-1">
          <CardTitle>
            <h2 className="text-base">{title}</h2>
          </CardTitle>
          <CardDescription>{description}</CardDescription>
        </div>
      </CardHeader>
      <CardContent>{link}</CardContent>
    </Card>
  );
}

const linkClass = "text-sm font-medium text-primary underline underline-offset-4";

/**
 * One launch on the dashboard, with how far its assets have come (the API's counts). The solution count
 * is passed in (counted from the solutions list, the one place the launch's solutions are read from). The name warnings are the API's: the launch's detail is read
 * here, so the launch page opens from the same cache.
 */
function LaunchCard({
  launch,
  solutionCount,
}: {
  launch: LaunchListItem;
  solutionCount: number | null;
}) {
  const warnings = useLaunch(launch.id).data?.name_warnings ?? [];
  return (
    <Card className="gap-3 py-5">
      <CardHeader>
        <CardTitle>
          <h3 className="text-lg">
            <Link
              to="/launches/$launchId"
              params={{ launchId: launch.id }}
              className="text-primary underline underline-offset-4"
            >
              {launch.name}
            </Link>
          </h3>
        </CardTitle>
        <CardDescription>{launch.description ?? "Description not provided"}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-2 text-sm">
        <p>
          Target date: {launch.target_date ? formatDate(launch.target_date) : "(None)"}
          {solutionCount !== null && <> · {plural(solutionCount, "solution")}</>}
        </p>
        <ReadinessBar readiness={launch.readiness} />
        {/* The API's count: the drafts this person holds the approver role for. Left out at 0, so a person who
            reviews nothing sees no line. */}
        {launch.readiness.ready_for_my_review > 0 && (
          <p className="font-medium">
            <StatusLabel
              label={`Waiting for your review: ${launch.readiness.ready_for_my_review}`}
              icon={CELL_STATUS.ready_for_review.icon}
            />
          </p>
        )}
        {warnings.length > 0 && (
          <div className="space-y-1">
            <Badge variant="outline">
              <TriangleAlert aria-hidden />
              Naming warning
            </Badge>
            <NameWarnings warnings={warnings} className="space-y-1 text-muted-foreground" />
          </div>
        )}
      </CardContent>
    </Card>
  );
}

/** The user's launches as cards, the "Not in a launch" card, and the way to create a launch. */
function LaunchesSection() {
  const { data: me } = useMe();
  const launches = useLaunches();
  const solutions = useSolutions();
  const canWrite = can(me, "context:write");

  const countFor = (launchId: string) =>
    solutions.data ? solutions.data.filter((s) => s.launch_id === launchId).length : null;
  const unassigned = solutions.data?.filter((s) => s.launch_id === null).length ?? 0;

  // The dialog wraps the section, so it stays open while the empty state gives way to the list.
  return (
    <CreateLaunchDialog>
      <ImportWizard>
        <section aria-labelledby="launches-heading" className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 id="launches-heading" className="text-xl">
              Launches
            </h2>
            {launches.data && launches.data.length > 0 && (
              <div className="flex flex-wrap items-center gap-2">
                <ImportWizardButton describedBy="launch-permission" />
                <CreateLaunchButton disabled={!canWrite} describedBy="launch-permission" />
              </div>
            )}
          </div>
          {launches.data && launches.data.length > 0 && !canWrite && (
            <PermissionNote id="launch-permission">
              You can read launches but not create them. Contact your administrator to get access.
            </PermissionNote>
          )}
          {launches.isPending && <p role="status">Loading launches...</p>}
          {launches.isError && (
            <ErrorAlert>{errorMessage(launches.error, "load launches")}</ErrorAlert>
          )}
          {launches.data?.length === 0 && (
            <EmptyState
              icon={<BrandIcon slot="empty" fallback={Rocket} />}
              title="No launches yet"
              description={
                canWrite
                  ? "Create a launch or import an Aha! export to start."
                  : "Launches appear here once someone creates one."
              }
              action={
                canWrite ? (
                  <div className="flex flex-wrap justify-center gap-2">
                    <CreateLaunchButton />
                    <ImportWizardButton />
                  </div>
                ) : undefined
              }
            />
          )}
          {launches.data && launches.data.length > 0 && (
            <ul className="grid gap-4 md:grid-cols-2" aria-label="Launches">
              {launches.data.map((launch) => (
                <li key={launch.id}>
                  <LaunchCard launch={launch} solutionCount={countFor(launch.id)} />
                </li>
              ))}
            </ul>
          )}
          {unassigned > 0 && (
            <Card className="gap-3 py-5">
              <CardHeader>
                <CardTitle>
                  <h3 className="text-lg">Not in a launch</h3>
                </CardTitle>
                <CardDescription>
                  {plural(unassigned, "solution")} not in a launch. Anyone who can read solutions
                  can open them.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <Link to="/solutions" className={linkClass}>
                  Open solutions
                </Link>
              </CardContent>
            </Card>
          )}
        </section>
      </ImportWizard>
    </CreateLaunchDialog>
  );
}

/** Home is the launches dashboard: every launch first, then the catalog and activity. */
export function HomePage() {
  const { data: me } = useMe();
  return (
    <section className="space-y-8">
      <PageHeader
        eyebrow="GTM Launch Studio"
        title={me ? `Welcome, ${me.display_name}` : "Welcome"}
        description="Plan the launch assets each solution's tier needs, and draft them from its context."
        icon={<BrandIcon slot="welcome" fallback={Rocket} className="size-16" />}
        actions={<ApiStatusBadge />}
      />
      {can(me, "solution:read") && <LaunchesSection />}
      <div className="grid gap-4 md:grid-cols-2">
        {can(me, "catalog:read") && (
          <AreaCard
            slot="catalog"
            fallback={BookOpen}
            title="Catalog"
            description="The tiers, gates, asset types and brand rules every draft follows."
            link={
              <Link to="/catalog" className={linkClass}>
                Open the catalog
              </Link>
            }
          />
        )}
        {can(me, "audit:read") && (
          <AreaCard
            slot="activity"
            fallback={History}
            title="Activity"
            description="Who changed what, and when."
            link={
              <Link to="/activity" className={linkClass}>
                Open activity
              </Link>
            }
          />
        )}
      </div>
    </section>
  );
}
