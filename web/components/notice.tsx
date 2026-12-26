/** One problem in words; an ended session links to the one thing that helps. */
import { SESSION_ENDED } from "@/lib/control-client";

export function Notice({
  text,
  next = "/trade",
}: {
  text: string;
  /** The page to come back to after signing in. */
  next?: string;
}) {
  return (
    <p role="alert">
      {text === SESSION_ENDED ? (
        <a href={`/auth/start?next=${next}`}>{text}</a>
      ) : (
        text
      )}
    </p>
  );
}
