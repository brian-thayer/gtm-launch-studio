import type { ReactNode } from "react";
import { Link } from "@tanstack/react-router";
import { BookOpen, History, Layers, Rocket, type LucideIcon } from "lucide-react";
import { BrandIcon, PageHeader } from "@/components/brand";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useHealth } from "@/hooks/useHealth";
import { can, useMe } from "@/hooks/useMe";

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
    <Card>
      <CardHeader className="flex-row items-center gap-4">
        <BrandIcon slot={slot} fallback={fallback} />
        <div className="space-y-1">
          <CardTitle>
            <h2 className="text-lg">{title}</h2>
          </CardTitle>
          <CardDescription>{description}</CardDescription>
        </div>
      </CardHeader>
      <CardContent>{link}</CardContent>
    </Card>
  );
}

const linkClass = "text-sm font-medium text-primary underline underline-offset-4";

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
      <div className="grid gap-4 md:grid-cols-2">
        {can(me, "solution:read") && (
          <div className="md:col-span-2">
            <AreaCard
              slot="solutions"
              fallback={Layers}
              title="Solutions"
              description="Add context to a solution, set its tier and generate the drafts that tier needs."
              link={
                <Button asChild>
                  <Link to="/solutions">Open solutions</Link>
                </Button>
              }
            />
          </div>
        )}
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
