import { Minus, Pencil, Plus, type LucideIcon } from "lucide-react";
import type { FactChange } from "@/api/types";
import { Badge } from "@/components/ui/badge";
import { percentChanged } from "@/lib/imports";

// Each kind is a word and an icon, never a colour alone.
const KIND: Record<FactChange["kind"], { label: string; icon: LucideIcon }> = {
  added: { label: "Added", icon: Plus },
  changed: { label: "Changed", icon: Pencil },
  retired: { label: "Retired", icon: Minus },
};

function Value({ caption, text }: { caption: string; text: string | null }) {
  return (
    <>
      <dt className="text-muted-foreground">{caption}</dt>
      <dd className="line-clamp-4 break-words whitespace-pre-wrap">{text || "(None)"}</dd>
    </>
  );
}

/**
 * The facts one import added, changed (old and new value, with how much of the text changed) and retired
 * for one solution. The size is the API's `change_ratio` as a percentage: the UI never bands it.
 */
export function FactChangeList({ changes }: { changes: FactChange[] }) {
  if (changes.length === 0) return <p className="text-sm text-muted-foreground">No fact changes</p>;
  return (
    <ul aria-label="Fact changes" className="space-y-2">
      {changes.map((change) => {
        const { label, icon: Icon } = KIND[change.kind];
        return (
          <li key={`${change.kind}:${change.keypath}`} className="space-y-1 rounded-md border p-2">
            <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
              <Badge variant="outline">
                <Icon aria-hidden />
                {label}
              </Badge>
              {change.label}
              {change.kind === "changed" && (
                <span className="text-xs font-normal text-muted-foreground">
                  {percentChanged(change.change_ratio)}
                </span>
              )}
            </p>
            <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
              {change.kind === "changed" && <Value caption="Old value" text={change.old} />}
              {change.kind === "retired" ? (
                <Value caption="Last value" text={change.old} />
              ) : (
                <Value
                  caption={change.kind === "changed" ? "New value" : "Value"}
                  text={change.new}
                />
              )}
            </dl>
          </li>
        );
      })}
    </ul>
  );
}
