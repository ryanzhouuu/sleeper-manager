import { afterEach, expect, test, vi } from "vitest";
import {
  JOB_TIMEOUT_MS,
  runAnalysis,
  type AnalysisStore,
  type RunJob,
} from "../src/run-analysis";

const DOCUMENT = '{"schema": 1, "verdict": {"code": "helps"}}';

function fakeStore(request: string | null = '{"schema": 1}') {
  const events: string[][] = [];
  const store: AnalysisStore = {
    claim: async (id) => {
      events.push(["claim", id]);
      return request;
    },
    finish: async (id, result) => {
      events.push(["finish", id, result]);
    },
    fail: async (id, error) => {
      events.push(["fail", id, error]);
    },
  };
  return { events, store };
}

function finishes(stdout: string, exitCode = 0): RunJob {
  return async () => ({ exitCode, stdout });
}

afterEach(() => {
  vi.useRealTimers();
});

test("a finished job stores its document", async () => {
  const { events, store } = fakeStore();
  const run = vi.fn(finishes(DOCUMENT));

  await runAnalysis("one", store, run);

  expect(run).toHaveBeenCalledExactlyOnceWith('{"schema": 1}');
  expect(events).toEqual([
    ["claim", "one"],
    ["finish", "one", DOCUMENT],
  ]);
});

test("a nonzero exit is a crash, even with output", async () => {
  const { events, store } = fakeStore();

  await runAnalysis("one", store, finishes(DOCUMENT, 1));

  expect(events.at(-1)).toEqual(["fail", "one", "crashed"]);
});

test.each(["", "Traceback", "[]", "null", '{"schema": 2}'])(
  "output %j is not a result document",
  async (stdout) => {
    const { events, store } = fakeStore();

    await runAnalysis("one", store, finishes(stdout));

    expect(events.at(-1)).toEqual(["fail", "one", "bad_output"]);
  },
);

test("a job that never ends is marked timed out", async () => {
  vi.useFakeTimers();
  const { events, store } = fakeStore();

  const running = runAnalysis("one", store, () => new Promise(() => {}));
  await vi.advanceTimersByTimeAsync(JOB_TIMEOUT_MS);
  await running;

  expect(JOB_TIMEOUT_MS).toBe(300_000);
  expect(events.at(-1)).toEqual(["fail", "one", "timed_out"]);
});

test("an already claimed analysis runs nothing", async () => {
  const { events, store } = fakeStore(null);
  const run = vi.fn(finishes(DOCUMENT));

  await runAnalysis("one", store, run);

  expect(run).not.toHaveBeenCalled();
  expect(events).toEqual([["claim", "one"]]);
});

test("a container that fails to start still marks the analysis failed", async () => {
  const { events, store } = fakeStore();

  await runAnalysis("one", store, async () => {
    throw new Error("no capacity");
  });

  expect(events.at(-1)).toEqual(["fail", "one", "crashed"]);
});
