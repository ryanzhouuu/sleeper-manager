/** Check reports before and after the owner proxy strips unknown fields. */
import { expect, it } from "vitest";
import fixture from "@/test/fixtures/league-trades.json";
import { parseLeagueTrades, packageValue, type Report } from "./league-trades";

const report = parseLeagueTrades(fixture).result as Report;

it("counts signed values once per player and refuses partial totals", () => {
  expect(packageValue(["a", "b"], report)).toBe(23.4);
  expect(packageValue(["a", "z"], report)).toBeNull();
  expect(packageValue([], report)).toBe(0);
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
    { ...fixture, result: { schema: 1, error: { text: "Unavailable" } } },
  ]) {
    expect(parseLeagueTrades(parseLeagueTrades(input))).toEqual(input);
  }
});
