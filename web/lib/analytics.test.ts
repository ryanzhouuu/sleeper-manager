import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RUNS, SUMMARY } from "@/test/analytics";
import {
  duration,
  failureText,
  fetchAnalytics,
  fetchRuns,
  minutes,
  parseAnalytics,
  parseRuns,
  runTitle,
  sortPeople,
} from "./analytics";

const [offer] = RUNS.runs;
const player = (name: string) => ({ id: name, name });

describe("times", () => {
  it.each([
    [0.4, "0 sec"],
    [28, "28 sec"],
    [59.6, "1 min"],
    [72, "1 min 12"],
    [420, "7 min"],
  ])("waits %s seconds as %s", (seconds, text) => {
    expect(duration(seconds)).toBe(text);
  });

  it.each([
    [0, "0 min"],
    [1, "under 1 min"],
    [59, "under 1 min"],
    [89, "1 min"],
    [420, "7 min"],
  ])("totals %s seconds as %s", (seconds, text) => {
    expect(minutes(seconds)).toBe(text);
  });
});

describe("titles", () => {
  const search = { tool: "search" as const, teams: 2 };

  it.each([
    [offer, "Alex Sarr for Franz Wagner"],
    [{ ...offer, teams: 3, give: [], get: [] }, "3-team trade"],
    [
      { ...search, give: [player("Jalen Duren")], get: [] },
      "deals sending Jalen Duren",
    ],
    [
      { ...search, give: [], get: [player("Walker Kessler")] },
      "deals for Walker Kessler",
    ],
    [
      { ...search, give: [player("A"), player("C")], get: [player("B")] },
      "deals sending A, C for B",
    ],
  ])("names a run: %#", (run, title) => {
    expect(runTitle(run)).toBe(title);
  });

  it.each([
    [{}, "klintman fc’s search for Walker Kessler timed out."],
    [
      { reason: "not_queued", give: [player("A")], get: [] },
      "klintman fc’s search sending A could not be started.",
    ],
    [
      { ...offer, name: "geeg", reason: "bad_output" },
      "geeg’s offer of Alex Sarr for Franz Wagner returned something unreadable.",
    ],
    [
      { ...offer, name: "geeg", teams: 3, reason: "crashed" },
      "geeg’s 3-team trade stopped unexpectedly.",
    ],
  ])("says what failed: %#", (change, text) => {
    expect(failureText({ ...SUMMARY.failures[0], ...change })).toBe(text);
  });
});

it("sorts by the chosen column, largest first, then by name", () => {
  const people = [
    ...SUMMARY.people,
    { ...SUMMARY.people[0], id: "m3", name: "bigdeeber" },
  ];
  const order = (column: "offers" | "searches" | "compute") =>
    sortPeople(people, column).map(({ name }) => name);

  expect(order("offers")).toEqual(["bigdeeber", "free agency", "klintman fc"]);
  expect(order("searches")[0]).toBe("klintman fc");
  expect(order("compute")[0]).toBe("klintman fc");
});

describe("documents", () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
    fetchMock.mockReset();
  });
  afterEach(() => vi.unstubAllGlobals());

  it("reads a summary for one range", async () => {
    fetchMock.mockResolvedValue(
      Response.json({ status: "analytics", ...SUMMARY, extra: 1 }),
    );

    expect(await fetchAnalytics("week")).toEqual({
      status: "ok",
      data: SUMMARY,
    });
    expect(fetchMock.mock.calls[0][0]).toBe("/manage/api/analytics?range=week");
  });

  it("reads one page of runs with its filters", async () => {
    fetchMock.mockResolvedValue(Response.json({ status: "runs", ...RUNS }));

    expect(await fetchRuns({ member: "m1", tool: "", page: 2 })).toEqual({
      status: "ok",
      data: RUNS,
    });
    expect(fetchMock.mock.calls[0][0]).toBe(
      "/manage/api/runs?member=m1&tool=&page=2",
    );
  });

  it.each([{ refused: true }, { deals: 0 }, null])(
    "keeps each kind of outcome: %#",
    (outcome) => {
      const [run] = parseRuns({ ...RUNS, runs: [{ ...offer, outcome }] }).runs;

      expect(run.outcome).toEqual(outcome);
    },
  );

  it("rejects unusable documents", () => {
    expect(() => parseAnalytics({ ...SUMMARY, range: "year" })).toThrow();
    expect(() =>
      parseAnalytics({ ...SUMMARY, timezone: "Mars/Base" }),
    ).toThrow();
    expect(() => parseAnalytics({ ...SUMMARY, people: null })).toThrow();
    for (const damage of [{ outcome: {} }, { tool: "x" }, { state: "x" }])
      expect(() =>
        parseRuns({ ...RUNS, runs: [{ ...offer, ...damage }] }),
      ).toThrow();
  });
});
