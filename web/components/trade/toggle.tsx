import { useId } from "react";

/** One on/off setting; the hint is read after the name instead of as part of it. */
export function Toggle({
  label,
  hint,
  checked,
  onChange,
}: {
  label: string;
  hint: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  const described = useId();
  return (
    <div className="toggle">
      <label>
        {label}
        <input
          type="checkbox"
          role="switch"
          checked={checked}
          aria-describedby={described}
          onChange={(event) => onChange(event.target.checked)}
        />
      </label>
      <p id={described} className="pick-detail">
        {hint}
      </p>
    </div>
  );
}
