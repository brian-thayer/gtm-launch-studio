import { useState, type KeyboardEvent } from "react";
import type { UserEntry } from "@/api/types";
import { Input } from "@/components/ui/input";
import { useUserSearch } from "@/hooks/useLaunches";
import { cn } from "@/lib/utils";

/**
 * A search box over `GET /api/users` that picks one person (the ARIA combobox pattern: focus stays in the
 * input, the arrow keys move through the list, Enter picks, Escape closes). `excludeIds` hides people who
 * are already chosen elsewhere, such as the launch's members. The label is the caller's: point a
 * `<label htmlFor={id}>` at it.
 */
export function UserCombobox({
  id,
  value,
  onChange,
  excludeIds,
  disabled = false,
  describedBy,
}: {
  id: string;
  value: UserEntry | null;
  onChange: (user: UserEntry | null) => void;
  excludeIds: string[];
  disabled?: boolean;
  describedBy?: string;
}) {
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const search = useUserSearch(text.trim(), { enabled: open && !disabled });
  const options = (search.data ?? []).filter((user) => !excludeIds.includes(user.id));
  const activeIndex = Math.min(active, options.length - 1);
  const listId = `${id}-listbox`;
  const optionId = (user: UserEntry) => `${id}-option-${user.id}`;

  const choose = (user: UserEntry) => {
    setText(user.display_name);
    setOpen(false);
    onChange(user);
  };

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      setOpen(true);
      const step = event.key === "ArrowDown" ? 1 : -1;
      setActive(Math.max(0, Math.min(options.length - 1, activeIndex + step)));
    } else if (event.key === "Enter" && open && options[activeIndex]) {
      event.preventDefault();
      choose(options[activeIndex]);
    } else if (event.key === "Escape" && open) {
      event.preventDefault();
      setOpen(false);
    }
  };

  return (
    <div className="relative">
      <Input
        id={id}
        role="combobox"
        autoComplete="off"
        aria-expanded={open}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={
          open && options[activeIndex] ? optionId(options[activeIndex]) : undefined
        }
        aria-describedby={describedBy}
        disabled={disabled}
        value={text}
        onChange={(event) => {
          setText(event.target.value);
          setActive(0);
          setOpen(true);
          // Editing the text drops the pick: the button must not add the person it no longer names.
          if (value) onChange(null);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={onKeyDown}
      />
      {open && (
        <ul
          id={listId}
          role="listbox"
          aria-label="People"
          className="absolute z-50 mt-1 max-h-60 w-full overflow-auto rounded-md border bg-popover p-1 text-popover-foreground shadow-md"
        >
          {options.length === 0 ? (
            <li role="presentation" className="px-2 py-1.5 text-sm text-muted-foreground">
              {search.isFetching ? "Searching..." : "No people found"}
            </li>
          ) : (
            options.map((user, index) => (
              <li
                key={user.id}
                id={optionId(user)}
                role="option"
                aria-selected={index === activeIndex}
                // Keep focus in the input: a blur here would close the list before the click lands.
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => choose(user)}
                className={cn(
                  "cursor-pointer rounded-sm px-2 py-1.5 text-sm",
                  index === activeIndex && "bg-accent text-accent-foreground",
                )}
              >
                {user.display_name}
                {user.role_labels.length > 0 && (
                  <span className="ml-2 text-xs text-muted-foreground">
                    {user.role_labels.join(", ")}
                  </span>
                )}
              </li>
            ))
          )}
        </ul>
      )}
    </div>
  );
}
