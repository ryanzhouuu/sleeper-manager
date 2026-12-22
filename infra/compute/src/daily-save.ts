/** Take the daily save of slow data, and hand it to analyses. */
import type { RunJob } from "./run-analysis";

/** D1 rejects rows above 2 MB. */
export const MAX_SAVE_BYTES = 1_500_000;

export interface SaveStore {
  /** The Eastern date of the current save, or null before the first. */
  savedOn(): Promise<string | null>;
  save(takenOn: string, documentJson: string, now: string): Promise<void>;
}

/** Throws without touching the previous save when the new one is unusable. */
export async function takeDailySave(
  store: SaveStore,
  run: () => ReturnType<RunJob>,
  now: Date,
): Promise<void> {
  if ((await store.savedOn()) === easternDate(now)) return;
  const { exitCode, stdout } = await run();
  if (exitCode !== 0) throw new Error("Daily save job failed");
  if (stdout.length > MAX_SAVE_BYTES)
    throw new Error("Daily save is too large");
  const takenOn = saveDate(stdout);
  if (takenOn === null) throw new Error("Daily save is not a save document");
  await store.save(takenOn, stdout, now.toISOString());
}

export function easternDate(now: Date): string {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/New_York",
  }).format(now);
}

/** An unreadable save is left out, and the job fetches everything itself. */
export function jobInput(requestJson: string, saved: string | null): string {
  if (saved === null || saveDate(saved) === null) return requestJson;
  return JSON.stringify({
    ...JSON.parse(requestJson),
    snapshot: JSON.parse(saved),
  });
}

function saveDate(text: string): string | null {
  try {
    const document = JSON.parse(text) as Record<string, unknown> | null;
    return typeof document?.taken_on === "string" &&
      typeof document.data === "string"
      ? document.taken_on
      : null;
  } catch {
    return null;
  }
}
