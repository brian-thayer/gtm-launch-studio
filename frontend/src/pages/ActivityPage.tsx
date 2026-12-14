import { useState } from "react";
import { History } from "lucide-react";
import { ActivityFeed } from "@/components/ActivityFeed";
import { BrandIcon, PageHeader } from "@/components/brand";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { can, useMe } from "@/hooks/useMe";

type ActivityTab = "all" | "me";

/**
 * Everyone's activity needs `audit:read`; "My activity" is open to any signed-in user. Without the
 * permission the first tab isn't offered. If the permission is withdrawn later, the server answers 403 and
 * the feed shows the forbidden page.
 */
export function ActivityPage() {
  const { data: me } = useMe();
  const canReadAll = can(me, "audit:read");
  const [tab, setTab] = useState<ActivityTab>(canReadAll ? "all" : "me");
  const activeTab = canReadAll ? tab : "me";

  return (
    <section className="space-y-6">
      <PageHeader
        title="Activity"
        description="Who changed what, and when. Every change in the app is recorded here."
        icon={<BrandIcon slot="activity" fallback={History} />}
      />
      <Tabs value={activeTab} onValueChange={(value) => setTab(value as ActivityTab)}>
        <TabsList>
          {canReadAll && <TabsTrigger value="all">All activity</TabsTrigger>}
          <TabsTrigger value="me">My activity</TabsTrigger>
        </TabsList>
        {canReadAll && (
          <TabsContent value="all" className="pt-4">
            <ActivityFeed scope="all" />
          </TabsContent>
        )}
        <TabsContent value="me" className="pt-4">
          <ActivityFeed scope="me" />
        </TabsContent>
      </Tabs>
    </section>
  );
}
