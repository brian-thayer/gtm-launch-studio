import type { ReactNode } from "react";
import { ChevronRight } from "lucide-react";

/**
 * The trail to the current page: `Launches › R1.2027 › Alpha one`. Each earlier item is a link the caller
 * builds (so the router keeps the types of its paths), and the last item is the page itself, marked
 * `aria-current="page"`. The separators sit inside each earlier item as decoration, hidden from a screen reader, which reads the list.
 */
export function Breadcrumbs({ items }: { items: ReactNode[] }) {
  return (
    <nav aria-label="Breadcrumb">
      <ol className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
        {items.map((item, index) => {
          const last = index === items.length - 1;
          return (
            <li
              key={index}
              aria-current={last ? "page" : undefined}
              className="flex items-center gap-2"
            >
              {item}
              {!last && <ChevronRight aria-hidden className="size-4" />}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
