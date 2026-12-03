import { getRouteApi, useRouter } from "@tanstack/react-router";
import { isApiError } from "@/api/client";
import type { DevUserOption } from "@/api/types";
import { BrandLogo } from "@/components/brand";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useAuthActions } from "@/hooks/useAuthActions";
import { useAuthOptions } from "@/hooks/useAuthOptions";
import { safeNext, type LoginError } from "@/lib/navigation";

const loginRoute = getRouteApi("/login");

/** Where the OIDC provider's flow starts (S09). A plain link: the browser leaves the app for the IdP. */
const OIDC_LOGIN_URL = "/api/auth/oidc/login";

/** What `/login?error=...` says. The backend sends the code and never any detail about the account. */
const LOGIN_ERROR_MESSAGES: Record<LoginError, string> = {
  denied: "Your account isn't allowed to log in. If you need access, contact your administrator.",
  failed: "Could not log in. Try again.",
};

export function LoginPage() {
  const options = useAuthOptions();
  const { login } = useAuthActions();
  const { next, error } = loginRoute.useSearch();
  const router = useRouter();
  // The backend checks `next` again; the link carries it so the SSO callback returns to the same page.
  const target = safeNext(next);
  const ssoHref = target ? `${OIDC_LOGIN_URL}?next=${encodeURIComponent(target)}` : OIDC_LOGIN_URL;

  function logInAs(userId: string) {
    login.mutate(userId, {
      // `next` was checked by the route's `validateSearch`. `replace` keeps /login out of the Back button.
      onSuccess: () => router.history.replace(next ?? "/"),
    });
  }

  return (
    <div className="min-h-screen bg-muted">
      <div aria-hidden className="brand-stripe h-1" />
      <main className="mx-auto max-w-3xl space-y-6 px-6 py-16">
        <div className="flex flex-col items-start gap-6 rounded-xl border bg-card p-8 shadow-sm">
          <BrandLogo className="h-16" />
          <div className="space-y-1">
            <p className="eyebrow">Log in</p>
            <h1 className="text-3xl">GTM Launch Studio</h1>
            <p className="text-muted-foreground">Log in to plan, draft and review launch assets.</p>
          </div>
        </div>

        {options.isPending && <p role="status">Loading login options...</p>}
        {options.isError && (
          <p role="alert" className="text-destructive">
            Could not reach the server. Check that the API is running and reload the page.
          </p>
        )}
        {error && (
          <p role="alert" className="text-destructive">
            {LOGIN_ERROR_MESSAGES[error]}
          </p>
        )}
        {login.isError && (
          <p role="alert" className="text-destructive">
            {isApiError(login.error) && login.error.status === 404
              ? "Could not log in. That user is unknown or inactive."
              : "Could not log in. Try again."}
          </p>
        )}

        {options.data?.provider === "oidc" && (
          <Button asChild>
            <a href={ssoHref}>Log in with SSO</a>
          </Button>
        )}

        {options.data?.provider === "dev" && (
          <LoginDevUsers
            users={options.data.dev_users ?? []}
            pending={login.isPending}
            onLogIn={logInAs}
          />
        )}
      </main>
    </div>
  );
}

function LoginDevUsers({
  users,
  pending,
  onLogIn,
}: {
  users: DevUserOption[];
  pending: boolean;
  onLogIn: (userId: string) => void;
}) {
  return (
    <>
      <p role="note" className="rounded-md border border-warning bg-warning/15 px-3 py-2 text-sm">
        Development login: not for production
      </p>
      <ul className="grid gap-4 sm:grid-cols-2">
        {users.map((user) => (
          <li key={user.id}>
            <Card>
              <CardHeader>
                <CardTitle>{user.display_name}</CardTitle>
                <CardDescription className="flex flex-wrap gap-1">
                  {/* Before login there is only the role key: no label or kind to show. */}
                  {user.roles.map((role) => (
                    <Badge key={role} variant="outline">
                      {role}
                    </Badge>
                  ))}
                </CardDescription>
              </CardHeader>
              <CardContent>
                <Button
                  variant="outline"
                  aria-label={`Log in as ${user.display_name}`}
                  disabled={pending}
                  onClick={() => onLogIn(user.id)}
                >
                  Log in
                </Button>
              </CardContent>
            </Card>
          </li>
        ))}
      </ul>
    </>
  );
}
