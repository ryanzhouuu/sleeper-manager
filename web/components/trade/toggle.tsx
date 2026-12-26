import { useId, type ReactNode } from "react";

/** One on/off setting; the hint is read after the name instead of as part of it. */
export function Toggle({
  label,
  hint,
  checked,
  disabled = false,
  onChange,
}: {
  label: ReactNode;
  hint?: string;
  checked: boolean;
  disabled?: boolean;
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
          disabled={disabled}
          aria-describedby={hint && described}
          onChange={(event) => onChange(event.target.checked)}
        />
      </label>
      {hint ? (
        <p id={described} className="pick-detail">
          {hint}
        </p>
      ) : null}
    </div>
  );
}
