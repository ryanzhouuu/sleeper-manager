/** One thing went wrong, with the one action that may fix it. */
import { SESSION_ENDED } from "@/lib/control-client";
import { Notice } from "../notice";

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
  next,
}: {
  text: string;
  action: string;
  onAction: () => void;
  disabled?: boolean;
  next?: string;
}) {
  return (
    <div className="override">
      <Notice text={text} next={next} />
      {text === SESSION_ENDED ? null : (
        <button type="button" onClick={onAction} disabled={disabled}>
          {action}
        </button>
      )}
    </div>
  );
}
