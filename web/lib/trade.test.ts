import { describe, expect, it } from "vitest";
import setupFixture from "@/test/fixtures/trade-setup.json";
import tradesFixture from "@/test/fixtures/trades.json";
import { SAVED_SWAP, SWAP } from "@/test/pending";
import {
  isUnfinished,
  parseTrades,
  parseTradeSetup,
  type TradeResult,
} from "./trade";

/** A deep copy of the finished analysis, so a test can damage one field. */
function finished() {
  const trades = structuredClone(tradesFixture);
  const analysis = trades.analyses[1];
  return { trades, result: analysis.result as unknown as TradeResult };
}

describe("parseTrades", () => {
  it("reads every analysis the job can produce", () => {
    const { analyses } = parseTrades(tradesFixture);

    expect(analyses.map((analysis) => analysis.state)).toEqual([
      "running",
      "done",
      "done",
      "failed",
    ]);
    const [, done, refused, failed] = analyses;
    expect(done.result && "verdict" in done.result).toBe(true);
    expect(refused.result).toEqual({
      schema: 1,
      error: {
        code: "roster_changed",
        text: expect.stringContaining("Jaren Jackson Jr."),
        players: ["Jaren Jackson Jr."],
      },
    });
    expect(failed.error).toBe("timed_out");
  });

  it("reads who ran an offer, and everyone who has only for the commissioner", () => {
    const people = [{ id: "m1", name: "Free Agency" }];
    const all = parseTrades({ ...tradesFixture, people });

    expect(parseTrades(tradesFixture)).not.toHaveProperty("people");
    expect(all.people).toEqual(people);
    expect(all.analyses[2].by).toEqual([
      { name: "Free Agency", you: false, ran_at: "2026-12-22T17:50:00+00:00" },
    ]);
  });

  it("keeps the first team when the offer names one", () => {
    const { trades } = finished();
    Object.assign(trades.analyses[1].request, { my_roster_id: 4 });

    const [running, done] = parseTrades(trades).analyses;

    expect(done.request).toMatchObject({ my_roster_id: 4 });
    expect(running.request).not.toHaveProperty("my_roster_id");
  });

  it("reads results from before the data date was added", () => {
    const { trades, result } = finished();
    delete (result as Partial<TradeResult>).data_from;

    expect(parseTrades(trades).analyses[1].result).toMatchObject({
      data_from: null,
    });
  });

  it("keeps old results without inventing simulation counts or prices", () => {
    const forwarded = JSON.parse(JSON.stringify(parseTrades(tradesFixture)));
    const { result } = forwarded.analyses[1];
    expect(result.pending).toEqual([]);
    delete result.pending;
    expect(forwarded).toEqual(tradesFixture);
    expect(parseTrades(forwarded)).toEqual(parseTrades(tradesFixture));
  });

  it.each([
    [0, 0, 0],
    [200, -1, 0],
    [200, 199, 2],
    [200, 5, 0.5],
  ])(
    "rejects inconsistent counts (%i, %i, %i)",
    (total, improved, unchanged) => {
      const { trades, result } = finished();
      result.simulations = { total, improved, unchanged };
      expect(() => parseTrades(trades)).toThrow();
    },
  );

  it("requires a projection for every player when values are present", () => {
    const { trades, result } = finished();
    result.player_values = { replacement: null, weekly_points: { a: 30 } };
    expect(() => parseTrades(trades)).toThrow();
    result.player_values.weekly_points.x = 31;
    expect(parseTrades(trades).analyses[1].result).toMatchObject({
      player_values: result.player_values,
    });
  });

  it("reads the pending trades an offer and its result used", () => {
    const { trades, result } = finished();
    Object.assign(trades.analyses[1].request, { pending: [SAVED_SWAP] });
    Object.assign(result, { pending: [SWAP] });

    const parsed = parseTrades(trades);

    const [, { request, result: read }] = parsed.analyses;
    const { id, week, sides } = SWAP;
    expect(request.pending).toEqual([{ id, week, sides }]);
    expect(read).toMatchObject({ pending: [SWAP] });
    expect(parseTrades(JSON.parse(JSON.stringify(parsed)))).toEqual(parsed);
    Object.assign(result, { pending: [{ ...SWAP, sides: [] }] });
    expect(() => parseTrades(trades)).toThrow();
  });

  it("rejects an unknown verdict code", () => {
    const { trades, result } = finished();
    (result.verdict as { code: string }).code = "maybe";

    expect(() => parseTrades(trades)).toThrow();
  });

  it("rejects a missing period", () => {
    const { trades, result } = finished();
    result.periods.splice(1, 1);

    expect(() => parseTrades(trades)).toThrow();
  });

  it.each([
    ["state", "paused"],
    ["request", null],
    ["id", 4],
  ])("rejects an analysis with a bad %s", (field, value) => {
    const trades = structuredClone(tradesFixture);
    Object.assign(trades.analyses[0], { [field]: value });

    expect(() => parseTrades(trades)).toThrow();
  });

  it("rejects a finished analysis without a result", () => {
    const trades = structuredClone(tradesFixture);
    Object.assign(trades.analyses[1], { result: null });

    expect(() => parseTrades(trades)).toThrow();
  });
});

describe("parseTradeSetup", () => {
  it("treats a Worker without searches as disabled", () => {
    expect(parseTradeSetup(setupFixture).finder_enabled).toBeFalsy();
    expect(
      parseTradeSetup({ ...setupFixture, finder_enabled: true }).finder_enabled,
    ).toBe(true);
    expect(() =>
      parseTradeSetup({ ...setupFixture, finder_enabled: "1" }),
    ).toThrow();
  });

  it("keeps accented names and marks reserve players", () => {
    const setup = parseTradeSetup(setupFixture);

    expect(setup.me).toBe(6);
    expect(setup.you).toBe(6);
    expect(setup.teams[0].players[0].name).toBe("Luka Dončić");
    expect(setup.teams[0].players.at(-1)?.reserve).toBe(true);
  });

  it.each(["untouchable", "on_block"])(
    "refuses a player without %s",
    (field) => {
      const unmarked = structuredClone(setupFixture);
      Reflect.deleteProperty(unmarked.teams[0].players[0], field);

      expect(() => parseTradeSetup(unmarked)).toThrow();
    },
  );

  it("needs to know whether Sleeper gave its trade block", () => {
    expect(parseTradeSetup(setupFixture).trade_block).toBe(true);
    expect(() =>
      parseTradeSetup({ ...setupFixture, trade_block: null }),
    ).toThrow();
  });

  it("rejects a setup without the signed-in person's team", () => {
    expect(() => parseTradeSetup({ ...setupFixture, me: 99 })).toThrow();
  });
});

it("only queued and running analyses are unfinished", () => {
  const { analyses } = parseTrades(tradesFixture);

  expect(analyses.map(isUnfinished)).toEqual([true, false, false, false]);
});
