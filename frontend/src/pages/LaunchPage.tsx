import { getRouteApi, Link } from "@tanstack/react-router";
import { Rocket, SearchX } from "lucide-react";
import { isApiError } from "@/api/client";
import { BrandIcon, EmptyState, PageHeader } from "@/components/brand";
import { ForbiddenPage } from "@/components/ForbiddenPage";
import { ImportWizard, ImportWizardButton } from "@/components/imports/ImportWizard";
import { ActivityTab } from "@/components/launches/ActivityTab";
import { BoardTab } from "@/components/launches/BoardTab";
import { ImportsTab } from "@/components/launches/ImportsTab";
import { LaunchActions } from "@/components/launches/LaunchActions";
import { NameWarnings } from "@/components/launches/NameWarnings";
import { SolutionsTab } from "@/components/launches/SolutionsTab";
import { TeamTab } from "@/components/launches/TeamTab";
import { ErrorAlert, PermissionNote } from "@/components/solutions/shared";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useLaunch } from "@/hooks/useLaunches";
import { can, useMe } from "@/hooks/useMe";
import { errorMessage } from "@/lib/errors";
import { canManageLaunch } from "@/lib/launches";
import type { LaunchTab } from "@/lib/navigation";
import { formatDate } from "@/lib/time";

const launchRoute = getRouteApi("/authenticated/launches/$launchId");

const MANAGE_NOTE_ID = "launch-permission";
const WRITE_NOTE_ID = "launch-write-permission";

/**
 * One launch: its board, solutions, imports, team and activity. The open tab is kept in the URL
 * (`?tab=`), so a link or a reload opens the same tab. An unknown launch gets a 404 from the API and
 * "Launch not found" here. Every signed-in person can open every launch (ADR-0011), so a 404 never means
 * "you are not on the team".
 */
export function LaunchPage() {
  const { launchId } = launchRoute.useParams();
  const { tab = "board" } = launchRoute.useSearch();
  const navigate = launchRoute.useNavigate();
  const onTabChange = (next: LaunchTab) => void navigate({ search: { tab: next }, replace: true });
  const { data: me } = useMe();
  const detail = useLaunch(launchId);

  if (isApiError(detail.error) && detail.error.status === 403) {
    return <ForbiddenPage what="this launch" />;
  }
  if (isApiError(detail.error) && detail.error.status === 404) {
    return (
      <EmptyState
        icon={<BrandIcon slot="empty" fallback={SearchX} />}
        title="Launch not found"
        description="Check the address, or open Home to find the launch."
        action={
          <Link to="/" className="text-sm font-medium text-primary underline underline-offset-4">
            Open Home
          </Link>
        }
      />
    );
  }

  const launch = detail.data?.launch;
  const canManage = canManageLaunch(me, detail.data?.members ?? []);
  const canWrite = can(me, "context:write");

  // The wizard wraps the page, so it stays mounted while the page reloads behind it.
  return (
    <ImportWizard launchId={launchId}>
      <section className="space-y-6">
        <nav aria-label="Breadcrumb">
          <ol className="flex items-center gap-2 text-sm text-muted-foreground">
            <li>
              <Link to="/" className="text-primary underline underline-offset-4">
                Home
              </Link>
            </li>
            <li aria-hidden>/</li>
            <li aria-current="page">{launch?.name ?? "Launch"}</li>
          </ol>
        </nav>
        <PageHeader
          eyebrow="Launch"
          title={launch?.name ?? "Launch"}
          description={launch?.description ?? undefined}
          icon={<BrandIcon slot="launches" fallback={Rocket} />}
          actions={
            detail.data && (
              <>
                <Badge variant="secondary">
                  Target date: {launch?.target_date ? formatDate(launch.target_date) : "(None)"}
                </Badge>
                <ImportWizardButton describedBy={WRITE_NOTE_ID} />
                <LaunchActions
                  launch={detail.data.launch}
                  canManage={canManage}
                  permissionId={MANAGE_NOTE_ID}
                />
              </>
            )
          }
        />
        {detail.isPending && <p role="status">Loading launch...</p>}
        {detail.isError && <ErrorAlert>{errorMessage(detail.error, "load launch")}</ErrorAlert>}

        {detail.data && (
          <>
            {!canWrite && (
              <PermissionNote id={WRITE_NOTE_ID}>
                You can read this launch but not import into it. Contact your administrator to get
                access.
              </PermissionNote>
            )}
            {!canManage && (
              <PermissionNote id={MANAGE_NOTE_ID}>
                Only a launch owner or an administrator can rename or archive this launch, move its
                solutions out, or change its team and Aha! launch names. Ask the launch owner.
              </PermissionNote>
            )}
            {detail.data.name_warnings.length > 0 && (
              <div className="space-y-1 rounded-md border border-dashed p-3">
                <h2 className="text-sm font-medium">Naming warning</h2>
                <NameWarnings warnings={detail.data.name_warnings} />
              </div>
            )}
            <Tabs value={tab} onValueChange={(next) => onTabChange(next as LaunchTab)}>
              <TabsList>
                <TabsTrigger value="board">Board</TabsTrigger>
                <TabsTrigger value="solutions">Solutions</TabsTrigger>
                <TabsTrigger value="imports">Imports</TabsTrigger>
                <TabsTrigger value="team">Team</TabsTrigger>
                <TabsTrigger value="activity">Activity</TabsTrigger>
              </TabsList>
              <TabsContent value="board" className="pt-4">
                <BoardTab launchId={launchId} />
              </TabsContent>
              <TabsContent value="solutions" className="pt-4">
                <SolutionsTab
                  launchId={launchId}
                  canManage={canManage}
                  managePermissionId={MANAGE_NOTE_ID}
                />
              </TabsContent>
              <TabsContent value="imports" className="pt-4">
                <ImportsTab launchId={launchId} />
              </TabsContent>
              <TabsContent value="team" className="pt-4">
                <TeamTab
                  detail={detail.data}
                  canManage={canManage}
                  managePermissionId={MANAGE_NOTE_ID}
                />
              </TabsContent>
              <TabsContent value="activity" className="pt-4">
                <ActivityTab launchId={launchId} />
              </TabsContent>
            </Tabs>
          </>
        )}
      </section>
    </ImportWizard>
  );
}
