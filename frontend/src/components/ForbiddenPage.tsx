import { Link } from "@tanstack/react-router";
import { Lock } from "lucide-react";
import { BrandIcon } from "@/components/brand";

/**
 * Shown where the backend answered 403. The UI never works out for itself who may see a page: it hides
 * controls from `me.permissions`, and when the server still says no, it ends up here.
 */
export function ForbiddenPage({ what = "this page" }: { what?: string }) {
  return (
    <section className="flex items-start gap-5" aria-labelledby="forbidden-title">
      <BrandIcon slot="forbidden" fallback={Lock} />
      <div className="space-y-3">
        <h1 id="forbidden-title" className="text-2xl">
          You don't have access to {what}
        </h1>
        <p className="text-muted-foreground">
          Your roles don't include the permission it needs. If you need access, contact your
          administrator.
        </p>
        <Link to="/" className="text-sm font-medium text-primary underline underline-offset-4">
          Go to Home
        </Link>
      </div>
    </section>
  );
}
