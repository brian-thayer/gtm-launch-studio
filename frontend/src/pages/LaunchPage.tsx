import { getRouteApi, Link } from "@tanstack/react-router";
import { Rocket, SearchX } from "lucide-react";
import { isApiError } from "@/api/client";
import { BrandIcon, EmptyState, PageHeader } from "@/components/brand";
import { ForbiddenPage } from "@/components/ForbiddenPage";
import { LaunchActions } from "@/components/launches/LaunchActions";
import { NameWarnings } from "@/components/launches/NameWarnings";
import { SolutionsTab } from "@/components/launches/SolutionsTab";
import { TeamTab } from "@/components/launches/TeamTab";
import { ErrorAlert, PermissionNote } from "@/components/solutions/shared";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useLaunch } from "@/hooks/useLaunches";
import { useMe } from "@/hooks/useMe";
import { errorMessage } from "@/lib/errors";
import { canManageLaunch } from "@/lib/launches";
import type { LaunchTab } from "@/lib/navigation";
import { formatDate } from "@/lib/time";

const launchRoute = getRouteApi("/authenticated/launches/$launchId");

const MANAGE_NOTE_ID = "launch-permission";

/**
 * One launch: its solutions and its team. The open tab is kept in the URL (`?tab=`), so a link or a reload opens
 * the same tab. A person who isn't in the launch gets a 404 from the API and "Launch not found" here: the
 * page can't tell them whether it exists.
 */
export function LaunchPage() {
  const { launchId } = launchRoute.useParams();
  const { tab = "solutions" } = launchRoute.useSearch();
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
        description="It may not exist, or you may not be a member. Ask the launch owner to add you."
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

  return (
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
              <TabsTrigger value="solutions">Solutions</TabsTrigger>
              <TabsTrigger value="team">Team</TabsTrigger>
            </TabsList>
            <TabsContent value="solutions" className="pt-4">
              <SolutionsTab
                launchId={launchId}
                canManage={canManage}
                managePermissionId={MANAGE_NOTE_ID}
              />
            </TabsContent>
            <TabsContent value="team" className="pt-4">
              <TeamTab
                detail={detail.data}
                canManage={canManage}
                managePermissionId={MANAGE_NOTE_ID}
              />
            </TabsContent>
          </Tabs>
        </>
      )}
    </section>
  );
}
