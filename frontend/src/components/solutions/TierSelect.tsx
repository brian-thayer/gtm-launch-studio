import { Select } from "@/components/ui/select";
import { useTiers } from "@/hooks/useCatalog";

/**
 * The catalog's tiers as a select, with "(None)" for no tier (value ""). The options are the tiers in the order
 * the backend sent them: the UI keeps no tier names. Shared by the Plan tab and a launch's Solutions tab.
 * Pass a visible `<label htmlFor={id}>` or an `ariaLabel`.
 */
export function TierSelect({
  id,
  value,
  onChange,
  disabled = false,
  describedBy,
  ariaLabel,
}: {
  id?: string;
  value: string;
  onChange: (tierKey: string) => void;
  disabled?: boolean;
  /** The id of the text that explains the control: the help line, or why it is disabled. */
  describedBy?: string;
  ariaLabel?: string;
}) {
  const { tiers } = useTiers();
  return (
    <Select
      id={id}
      value={value}
      onChange={(event) => onChange(event.target.value)}
      disabled={disabled}
      aria-label={ariaLabel}
      aria-describedby={describedBy}
    >
      <option value="">(None)</option>
      {tiers.map((tier) => (
        <option key={tier.key} value={tier.key}>
          {tier.label}
        </option>
      ))}
    </Select>
  );
}
