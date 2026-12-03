import { Link } from "@tanstack/react-router";
import { SearchX } from "lucide-react";
import { BrandIcon, EmptyState } from "@/components/brand";

export function NotFoundPage() {
  return (
    <section aria-labelledby="not-found-title" className="space-y-6">
      <h1 id="not-found-title" className="text-3xl">
        We can't find this page
      </h1>
      <EmptyState
        icon={<BrandIcon slot="empty" fallback={SearchX} className="size-16" />}
        title="The page may have moved or the link is broken"
        description="Check the URL, or go to one of these pages."
        action={
          <Link to="/" className="text-sm font-medium text-primary underline underline-offset-4">
            Go to Home
          </Link>
        }
      />
    </section>
  );
}
