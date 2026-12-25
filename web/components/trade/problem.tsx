/** One thing went wrong, with the one action that may fix it. */
export function failure(
  what: "analysis" | "search",
  error: string | null,
): string {
  if (error === "timed_out")
    return `The ${what} took too long and was stopped.`;
  if (error === "not_queued") return `The ${what} could not be started.`;
  return `The ${what} stopped unexpectedly.`;
}

export function Problem({
  text,
  action,
  onAction,
  disabled = false,
}: {
  text: string;
  action: string;
  onAction: () => void;
  disabled?: boolean;
}) {
  return (
    <div className="override">
      <p role="alert">{text}</p>
      <button type="button" onClick={onAction} disabled={disabled}>
        {action}
      </button>
    </div>
  );
}
