import { describe, expect, it } from "vitest";
import finderFixture from "@/test/fixtures/trade-finder.json";
import { SWAP } from "@/test/pending";
import { parseFinder, type FinderResult } from "./trade-finder";

const queued = {
  status: "trade_finder",
  id: "a".repeat(32),
  state: "queued",
  created_at: "2026-12-22T18:00:00+00:00",
  result: null,
  error: null,
};

type Damage = (job: typeof finderFixture) => void;

function damaged(change: Damage) {
  const job = structuredClone(finderFixture);
  change(job);
  return job;
}

describe("parseFinder", () => {
  it("reads a search that is still waiting", () => {
    expect(parseFinder(queued)).toEqual(queued);
    expect(parseFinder({ ...queued, state: "running" }).state).toBe("running");
  });

  it("reads every offer of a finished search", () => {
    const result = parseFinder(finderFixture).result as FinderResult;

    expect(result.offers).toHaveLength(finderFixture.result.offers.length);
    expect(result.offers[0]).toMatchObject({
      fit: "strong",
      totals: { give: 47, get: 54 },
      draft: { their_roster_id: 3, give: ["a", "b", "c"] },
    });
    expect(result.offers[0].grades[0].simulations.total).toBe(200);
    expect(result).toMatchObject({ verified: 8, incomplete: false });
    expect(result.player_values.trade_values?.a).toBe(36);
  });

  it("reads the pending trades a search used", () => {
    const job = damaged((job) => {
      Object.assign(job.result, { pending: [SWAP] });
    });
    const parsed = parseFinder(job);

    expect(parsed.result).toMatchObject({ pending: [SWAP] });
    expect(parseFinder(JSON.parse(JSON.stringify(parsed)))).toEqual(parsed);
    expect(parseFinder(finderFixture).result).toMatchObject({ pending: [] });
  });

  it("names the searching team when an offer leaves it out", () => {
    const [offer] = (parseFinder(finderFixture).result as FinderResult).offers;

    expect(finderFixture.result.offers[0].draft).not.toHaveProperty(
      "my_roster_id",
    );
    expect(offer.draft.my_roster_id).toBe(6);
  });

  it("reads a result saved before IR moves were listed", () => {
    const job = damaged((job) => {
      for (const { changes } of job.result.offers[0].grades)
        delete (changes as Partial<typeof changes>).reserve;
    });
    const [offer] = (parseFinder(job).result as FinderResult).offers;

    expect(offer.grades[0].changes).toEqual({ dropped: [], added: [] });
  });

  it("reads a search without matches", () => {
    const job = damaged((job) => {
      job.result.offers = [];
    });

    expect(parseFinder(job).result).toMatchObject({ offers: [], verified: 8 });
  });

  it("keeps structured refusals and failures", () => {
    const error = { code: "roster_changed", text: "Moved.", players: ["A"] };
    const refused = {
      ...queued,
      state: "done",
      result: { schema: 1, error },
    };

    expect(parseFinder(refused).result).toEqual({ schema: 1, error });
    expect(
      parseFinder({ ...queued, state: "failed", error: "timed_out" }).error,
    ).toBe("timed_out");
  });

  it.each([
    { state: "done" },
    { state: "failed" },
    { state: "lost" },
    { id: "short" },
    { id: "A".repeat(32) },
    { error: "crashed" },
    { result: finderFixture.result },
    { status: "trades" },
  ])("rejects an inconsistent job %#", (change) => {
    expect(() => parseFinder({ ...queued, ...change })).toThrow();
  });

  it.each<[string, Damage]>([
    ["tier", (job) => (job.result.offers[0].fit = "possible")],
    ["group", (job) => (job.result.offers[0].group = "")],
    ["one grade", (job) => job.result.offers[0].grades.pop()],
    ["swapped grades", (job) => job.result.offers[0].grades.reverse()],
    ["other players", (job) => (job.result.offers[0].draft.give = ["b"])],
    ["opponent", (job) => (job.result.offers[0].draft.their_roster_id = 7)],
    [
      "simulation totals",
      (job) => (job.result.offers[0].grades[1].simulations.total = 100),
    ],
    [
      "named drops",
      (job) => (job.result.offers[0].draft.my_drops = ["d"] as never),
    ],
    [
      "IR move",
      (job) => (job.result.offers[0].grades[0].changes.reserve.count = 1),
    ],
    ["disparity", (job) => (job.result.offers[0].disparity = 25.1)],
    ["package total", (job) => (job.result.offers[0].totals.give = 0)],
    [
      "period change",
      (job) => (job.result.offers[0].grades[0].periods[3].change = NaN),
    ],
    ["verified count", (job) => (job.result.verified = 3)],
    ["screened count", (job) => (job.result.screened = -1)],
    ["start week", (job) => (job.result.offers[0].draft.start_week = 12)],
    [
      "missing price",
      (job) => (job.result.player_values.trade_values.a = null as never),
    ],
    ["schema", (job) => (job.result.schema = 2)],
  ])("rejects a result with a bad %s", (_, change) => {
    expect(() => parseFinder(damaged(change))).toThrow();
  });
});
