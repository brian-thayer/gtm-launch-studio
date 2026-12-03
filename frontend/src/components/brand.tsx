/**
 * The catalog's logo and pictograms (ADR-0008). Both are decorative (`alt=""`): the text next to them
 * carries the meaning. When the catalog has no image for a slot, or the file fails to load, the logo
 * renders nothing and an icon falls back to a lucide icon, so no page ever shows a broken image.
 */
import { useState, type ReactNode } from "react";
import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import { useBranding } from "@/theme/branding";

/** The logo lock-up. At 56 px high it is about 66 px wide: the guide's digital minimum is 65 px (p.13). */
export function BrandLogo({ className }: { className?: string }) {
  const url = useBranding()?.logo_url;
  const [failed, setFailed] = useState<string | null>(null);
  if (!url || failed === url) return null;
  return (
    <img
      src={url}
      alt=""
      data-testid="brand-logo"
      className={cn("h-14 w-auto min-w-[65px]", className)}
      onError={() => setFailed(url)}
    />
  );
}

/**
 * A brand pictogram for a UI slot (`documents`, `empty`, `error`, ...), for 32 px and larger. Small
 * controls use lucide icons directly instead.
 */
export function BrandIcon({
  slot,
  fallback: Fallback,
  className,
}: {
  slot: string;
  fallback: LucideIcon;
  className?: string;
}) {
  const url = useBranding()?.icons[slot];
  const [failed, setFailed] = useState<string | null>(null);
  const size = cn("size-12 shrink-0", className);
  if (url && failed !== url) {
    return (
      <img
        src={url}
        alt=""
        data-slot={slot}
        className={cn("object-contain", size)}
        onError={() => setFailed(url)}
      />
    );
  }
  return (
    <span
      aria-hidden
      data-slot={slot}
      className={cn("grid place-items-center rounded-lg bg-primary/10 text-primary", size)}
    >
      <Fallback className="size-1/2" strokeWidth={1.75} />
    </span>
  );
}

/** A page's title block: pictogram, eyebrow, the page's one `h1`, a description and actions. */
export function PageHeader({
  title,
  eyebrow,
  description,
  icon,
  actions,
}: {
  title: ReactNode;
  eyebrow?: string;
  description?: ReactNode;
  icon?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-center gap-5 border-b pb-6">
      {icon}
      <div className="min-w-0 flex-1 space-y-1">
        {eyebrow && <p className="eyebrow">{eyebrow}</p>}
        <h1 className="text-3xl">{title}</h1>
        {description && <p className="text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

/** What a page or panel shows when it has nothing yet: what will appear, and how to add it. */
export function EmptyState({
  title,
  description,
  icon,
  action,
}: {
  title: string;
  description?: ReactNode;
  icon?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-lg border border-dashed px-6 py-12 text-center">
      {icon}
      <h2 className="text-lg">{title}</h2>
      {description && <p className="max-w-md text-sm text-muted-foreground">{description}</p>}
      {action}
    </div>
  );
}
