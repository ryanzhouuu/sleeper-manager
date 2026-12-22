/** Take one queued analysis from claimed to finished, whatever the container does. */

export const JOB_TIMEOUT_MS = 5 * 60 * 1000;

export type FailureReason = "timed_out" | "crashed" | "bad_output";

export interface AnalysisStore {
  /** The request JSON, or null unless the analysis was still queued. */
  claim(id: string, now: string): Promise<string | null>;
  finish(id: string, resultJson: string, now: string): Promise<void>;
  fail(id: string, error: FailureReason, now: string): Promise<void>;
}

export type RunJob = (
  requestJson: string,
) => Promise<{ exitCode: number; stdout: string }>;

const now = () => new Date().toISOString();

/** Claiming first makes a redelivered queue message harmless. */
export async function runAnalysis(
  id: string,
  store: AnalysisStore,
  run: RunJob,
): Promise<void> {
  const request = await store.claim(id, now());
  if (request === null) return;
  const outcome = await jobOutcome(run(request));
  if (outcome.failure !== undefined)
    return store.fail(id, outcome.failure, now());
  await store.finish(id, outcome.result, now());
}

type Outcome =
  | { failure: FailureReason; result?: undefined }
  | { failure?: undefined; result: string };

/** The container kills its own process; this limit covers a container that stops answering. */
async function jobOutcome(job: ReturnType<RunJob>): Promise<Outcome> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const deadline = new Promise<null>((resolve) => {
    timer = setTimeout(() => resolve(null), JOB_TIMEOUT_MS);
  });
  try {
    const output = await Promise.race([job, deadline]);
    if (output === null) return { failure: "timed_out" };
    if (output.exitCode !== 0) return { failure: "crashed" };
    return isResultDocument(output.stdout)
      ? { result: output.stdout }
      : { failure: "bad_output" };
  } catch (error) {
    console.error("Analysis container failed", String(error));
    return { failure: "crashed" };
  } finally {
    clearTimeout(timer);
  }
}

function isResultDocument(text: string): boolean {
  try {
    const document: unknown = JSON.parse(text);
    return (
      typeof document === "object" &&
      document !== null &&
      "schema" in document &&
      document.schema === 1
    );
  } catch {
    return false;
  }
}
