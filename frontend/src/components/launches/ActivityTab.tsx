import { ActivityFeed } from "@/components/ActivityFeed";

/** What happened in the launch and its solutions, newest first: the same feed as the Activity page. */
export function ActivityTab({ launchId }: { launchId: string }) {
  return (
    <section aria-labelledby="launch-activity-heading" className="space-y-3">
      <h2 id="launch-activity-heading" className="text-xl">
        Activity
      </h2>
      <ActivityFeed scope={{ launchId }} />
    </section>
  );
}
