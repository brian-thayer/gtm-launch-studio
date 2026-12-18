import type { ReactNode } from "react";
import { Link, Navigate, useRouterState } from "@tanstack/react-router";
import { BookOpen, ChevronsUpDown, History, House, Layers, type LucideIcon } from "lucide-react";
import type { Me } from "@/api/types";
import { BrandLogo } from "@/components/brand";
import { DraftingStatus } from "@/components/llm/DraftingStatus";
import { RoleBadge } from "@/components/RoleBadge";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useAuthActions } from "@/hooks/useAuthActions";
import { can, useMe } from "@/hooks/useMe";
import { cn } from "@/lib/utils";

const navLinkClass = cn(
  "flex items-center gap-3 rounded-md px-3 py-2 text-sm text-muted-foreground",
  "hover:bg-accent hover:text-foreground",
  "data-[status=active]:bg-primary/10 data-[status=active]:font-medium data-[status=active]:text-primary",
);

function NavItem({
  to,
  icon: Icon,
  label,
  exact = false,
  alsoActiveUnder,
}: {
  to: "/" | "/activity" | "/catalog" | "/solutions";
  icon: LucideIcon;
  label: string;
  exact?: boolean;
  /** A path prefix that also marks this item as the current one: Home is the launches dashboard, so it is current on a launch's page. */
  alsoActiveUnder?: string;
}) {
  const pathname = useRouterState({ select: (state) => state.location.pathname });
  const alsoActive = alsoActiveUnder !== undefined && pathname.startsWith(alsoActiveUnder);
  return (
    <li>
      <Link
        to={to}
        activeOptions={{ exact }}
        className={cn(navLinkClass, alsoActive && "bg-primary/10 font-medium text-primary")}
        aria-current={alsoActive ? "true" : undefined}
      >
        <Icon aria-hidden className="size-4 shrink-0" />
        {label}
      </Link>
    </li>
  );
}

function UserMenu({ me }: { me: Me }) {
  const { logout } = useAuthActions();
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-1 px-2" role="group" aria-label="Your roles">
        {me.role_info.map((role) => (
          <RoleBadge key={role.key} role={role} />
        ))}
      </div>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="ghost" className="w-full justify-between">
            <span className="truncate">{me.display_name}</span>
            <ChevronsUpDown aria-hidden />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent side="top" align="start" className="w-56">
          <DropdownMenuLabel className="font-normal text-muted-foreground">
            {me.email}
          </DropdownMenuLabel>
          <DropdownMenuItem asChild>
            <Link to="/activity">My activity</Link>
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem disabled={logout.isPending} onSelect={() => logout.mutate()}>
            Log out
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      {/* A 401 counts as logged out already; anything else (a 500, no network) leaves the user logged in. */}
      {logout.isError && (
        <p role="alert" className="px-2 text-xs text-destructive">
          Could not log out. Try again.
        </p>
      )}
    </div>
  );
}

/**
 * The shell for logged-in pages: a sidebar with the catalog's logo, the product name, the main navigation
 * and the user menu, then the page under the brand stripe. What it shows follows `me.permissions`, which
 * is presentation only: the backend checks every request. When `me` becomes null (log out, or a 401 from
 * any query) it sends the user to the login page.
 */
export function AppLayout({ children }: { children: ReactNode }) {
  const { data: me } = useMe();
  if (!me) return <Navigate to="/login" replace />;

  return (
    <div className="flex min-h-screen bg-background text-foreground">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-md focus:bg-background focus:px-3 focus:py-2"
      >
        Skip to content
      </a>
      <header className="sticky top-0 flex h-screen w-60 shrink-0 flex-col border-r bg-card">
        {/* Clearspace around the logo: about a third of its height (brand guide p.11). */}
        <Link
          to="/"
          aria-label="GTM Launch Studio home"
          className="m-2 block rounded-md px-4 pt-4 pb-3"
        >
          <BrandLogo />
          <span className="mt-4 block font-heading text-base font-medium tracking-[-0.02em]">
            GTM Launch Studio
          </span>
        </Link>
        <nav aria-label="Main" className="flex-1 overflow-y-auto px-3 py-2">
          <ul className="space-y-1">
            <NavItem to="/" icon={House} label="Home" exact alsoActiveUnder="/launches/" />
            {can(me, "solution:read") && (
              <NavItem to="/solutions" icon={Layers} label="Solutions" />
            )}
            {can(me, "catalog:read") && <NavItem to="/catalog" icon={BookOpen} label="Catalog" />}
            {can(me, "audit:read") && <NavItem to="/activity" icon={History} label="Activity" />}
          </ul>
        </nav>
        <div className="space-y-3 border-t p-3">
          <DraftingStatus />
          <UserMenu me={me} />
        </div>
      </header>
      <div className="flex min-w-0 flex-1 flex-col">
        <div aria-hidden className="brand-stripe h-1 shrink-0" />
        <main id="main" className="mx-auto w-full max-w-6xl flex-1 px-8 py-8">
          {children}
        </main>
      </div>
    </div>
  );
}
