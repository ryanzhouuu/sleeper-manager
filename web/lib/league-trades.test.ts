/** Check reports before and after the owner proxy strips unknown fields. */
import { expect, it } from "vitest";
import { parseTradeSetup } from "./trade";
import setup from "@/test/fixtures/trade-setup.json";
import fixture from "@/test/fixtures/league-trades.json";
import {
  packageValue,
  parseLeagueTrades,
  sideValue,
  teamRanking,
  type Report,
} from "./league-trades";

const report = parseLeagueTrades(fixture).result as Report;

it("counts signed values once per player and refuses partial totals", () => {
  expect(packageValue(["a", "b"], report)).toBe(63.4);
  expect(packageValue(["a", "z"], report)).toBeNull();
  expect(packageValue([], report)).toBe(0);
});

it("nets each side, or totals what it received without a benchmark", () => {
  const [first, second] = report.trades;
  expect(first.sides.map((side) => sideValue(side, report))).toEqual([
    -2.8, 2.8,
  ]);
  expect(sideValue(second.sides[1], report)).toBeNull();
  expect(sideValue(first.sides[1], { ...report, replacement: null })).toBe(
    54.4,
  );
});

it("ranks teams by total net value and counts trades it could not price", () => {
  expect(teamRanking(report, [6, 3, 5, 9])).toEqual([
    { roster_id: 3, trades: 2, net: 6.9, unpriced: 0 },
    { roster_id: 5, trades: 1, net: 0, unpriced: 1 },
    { roster_id: 9, trades: 0, net: 0, unpriced: 0 },
    { roster_id: 6, trades: 1, net: -2.8, unpriced: 0 },
  ]);
});

it("rejects a mismatched package and a missing player score", () => {
  const broken = structuredClone(fixture);
  broken.result.trades[0].sides[0].get = [];
  expect(() => parseLeagueTrades(broken)).toThrow();
  expect(() =>
    parseLeagueTrades({ ...fixture, result: { ...report, weekly_points: {} } }),
  ).toThrow();
});

it("round trips safe documents including refusals through both parsers", () => {
  for (const input of [
    fixture,
    {
      status: fixture.status,
      state: "done",
      result: { schema: 1, error: { text: "Unavailable" } },
    },
  ]) {
    expect(parseLeagueTrades(parseLeagueTrades(input))).toEqual(input);
  }
});

it("relays only a validated report alongside the roster setup", () => {
  const parsed = parseTradeSetup({
    ...setup,
    league_report: { ...fixture, user_id: "hidden" },
  });
  expect(parseTradeSetup(parsed).league_report).toEqual(fixture);
  for (const invalid of [
    { ...fixture, saved_at: "invalid" },
    { ...fixture, fresh_until: null },
    { ...fixture, result: { schema: 1, error: { text: "unavailable" } } },
    { ...fixture, result: { ...report, weekly_points: {} } },
    { ...fixture, state: "queued" },
  ]) {
    const data = parseTradeSetup({ ...setup, league_report: invalid });
    expect(data.league_report).toBeUndefined();
    expect(data.teams).toEqual(parsed.teams);
  }
});

it("requires scaled values for new reports and never substitutes scores for unpriced players", () => {
  for (const trade_values of [
    undefined,
    {},
    { ...report.trade_values, x: "60" },
  ]) {
    const league_report = { ...fixture, result: { ...report, trade_values } };
    expect(
      parseTradeSetup({ ...setup, league_report }).league_report,
    ).toBeUndefined();
  }
  const data = {
    ...report,
    trade_values: { ...report.trade_values, a: 0, b: null },
  };
  expect(packageValue(["a"], data)).toBe(0);
  expect(packageValue(["a", "b"], data)).toBeNull();
});
