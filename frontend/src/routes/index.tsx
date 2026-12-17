import type { QueryClient } from "@tanstack/react-query";
import {
  createRootRouteWithContext,
  createRoute,
  createRouter,
  Outlet,
  redirect,
  type RouterHistory,
} from "@tanstack/react-router";
import { AppLayout } from "@/components/AppLayout";
import { ServerErrorPage } from "@/components/ServerErrorPage";
import { meQuery } from "@/hooks/useMe";
import { boardSearch, type BoardSearch } from "@/lib/board";
import {
  LAUNCH_TABS,
  LOGIN_ERRORS,
  safeNext,
  SOLUTION_TABS,
  type LaunchTab,
  type LoginError,
  type SolutionTab,
} from "@/lib/navigation";
import { ActivityPage } from "@/pages/ActivityPage";
import { CatalogPage } from "@/pages/CatalogPage";
import { HomePage } from "@/pages/HomePage";
import { LaunchPage } from "@/pages/LaunchPage";
import { LoginPage } from "@/pages/LoginPage";
import { NotFoundPage } from "@/pages/NotFoundPage";
import { SolutionPage } from "@/pages/SolutionPage";
import { SolutionsPage } from "@/pages/SolutionsPage";
import { ThemeSync } from "@/theme/branding";

export interface RouterContext {
  queryClient: QueryClient;
}

// Code-based route tree. Everything except /login hangs under `authenticatedRoute`, so a new page is
// protected by adding it there. Attach new routes with `addChildren`.
// The root applies the catalog's theme (ADR-0008), so the login page wears it too.
const rootRoute = createRootRouteWithContext<RouterContext>()({
  component: () => (
    <>
      <ThemeSync />
      <Outlet />
    </>
  ),
});

const loginRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/login",
  // `next` is where to go after signing in. It is user-controlled, so only same-site paths get through.
  // `error` is what the SSO callback sends back; any other value is ignored.
  validateSearch: (search: Record<string, unknown>): { next?: string; error?: LoginError } => ({
    next: safeNext(search.next),
    error: LOGIN_ERRORS.find((known) => known === search.error),
  }),
  // Someone already signed in has no use for the login page. If `/me` can't be read, show the page anyway.
  beforeLoad: async ({ context, search }) => {
    const me = await context.queryClient.ensureQueryData(meQuery).catch(() => null);
    if (me) throw redirect({ href: search.next ?? "/" });
  },
  component: LoginPage,
});

const authenticatedRoute = createRoute({
  getParentRoute: () => rootRoute,
  id: "authenticated",
  beforeLoad: async ({ context, location }) => {
    const me = await context.queryClient.ensureQueryData(meQuery);
    if (!me) {
      throw redirect({
        to: "/login",
        search: { next: location.href === "/" ? undefined : location.href },
      });
    }
  },
  // The guard's `/me` call can fail (a 5xx, no network). That is not "signed out", so it gets its own page.
  // Only this route uses it: a page that fails while rendering keeps the router's stock error component.
  errorComponent: ServerErrorPage,
  component: () => (
    <AppLayout>
      <Outlet />
    </AppLayout>
  ),
});

const homeRoute = createRoute({
  getParentRoute: () => authenticatedRoute,
  path: "/",
  component: HomePage,
});

const activityRoute = createRoute({
  getParentRoute: () => authenticatedRoute,
  path: "/activity",
  component: ActivityPage,
});

const catalogRoute = createRoute({
  getParentRoute: () => authenticatedRoute,
  path: "/catalog",
  component: CatalogPage,
});

const solutionsRoute = createRoute({
  getParentRoute: () => authenticatedRoute,
  path: "/solutions",
  component: SolutionsPage,
});

const solutionRoute = createRoute({
  getParentRoute: () => authenticatedRoute,
  path: "/solutions/$solutionId",
  // The open tab lives in the URL. Any other value is dropped, so the page opens on Context. `asset` is the
  // asset key whose draft the Drafts tab opens on (a link from a board cell); the tab checks it is listed.
  validateSearch: (search: Record<string, unknown>): { tab?: SolutionTab; asset?: string } => ({
    tab: SOLUTION_TABS.find((known) => known === search.tab),
    asset: typeof search.asset === "string" && search.asset ? search.asset : undefined,
  }),
  component: SolutionPage,
});

const launchRoute = createRoute({
  getParentRoute: () => authenticatedRoute,
  path: "/launches/$launchId",
  // The open tab and the board's filters live in the URL. Any value the page doesn't know is dropped, so the
  // page opens on the Board with no filter.
  validateSearch: (search: Record<string, unknown>): { tab?: LaunchTab } & BoardSearch => ({
    tab: LAUNCH_TABS.find((known) => known === search.tab),
    ...boardSearch(search),
  }),
  component: LaunchPage,
});

// Unknown paths sit under the guard too: a signed-out visitor gets the login page, not a 404.
const notFoundRoute = createRoute({
  getParentRoute: () => authenticatedRoute,
  path: "$",
  component: NotFoundPage,
});

const routeTree = rootRoute.addChildren([
  loginRoute,
  authenticatedRoute.addChildren([
    homeRoute,
    activityRoute,
    catalogRoute,
    solutionsRoute,
    solutionRoute,
    launchRoute,
    notFoundRoute,
  ]),
]);

/** `history` is for tests (a memory history); the app uses the browser's. */
export function createAppRouter(queryClient: QueryClient, history?: RouterHistory) {
  return createRouter({ routeTree, context: { queryClient }, history });
}

declare module "@tanstack/react-router" {
  interface Register {
    router: ReturnType<typeof createAppRouter>;
  }
}
