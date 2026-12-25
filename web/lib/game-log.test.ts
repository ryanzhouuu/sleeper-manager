import { describe, expect, it } from "vitest";
import fixture from "@/test/fixtures/game-log.json";
import { byWeek, form, parseGameLog, tone } from "./game-log";

const { games } = parseGameLog(fixture);

describe("parseGameLog", () => {
  it("keeps every game, with a missed one unplayed", () => {
    expect(parseGameLog(fixture)).toEqual(fixture);
  });

  it.each([
    { ...fixture, games: null },
    { ...fixture, games: [{ ...fixture.games[0], date: "yesterday" }] },
    { ...fixture, games: [{ ...fixture.games[0], played: { fantasy: 40 } }] },
  ])("rejects an incomplete document", (value) => {
    expect(() => parseGameLog(value)).toThrow();
  });
});

it.each([
  [-2, "poor"],
  [19.9, "poor"],
  [20, "fair"],
  [29.9, "fair"],
  [30, "good"],
  [39.9, "good"],
  [40, "great"],
  [49.9, "great"],
  [50, "elite"],
])("rates %s fantasy points as %s", (points, expected) => {
  expect(tone(points)).toBe(expected);
});

it("groups games by week with the best score of each", () => {
  expect(
    byWeek(games).map(({ week, best, games }) => [week, best, games.length]),
  ).toEqual([
    [10, 40, 1],
    [9, 30, 3],
  ]);
  expect(byWeek([games[2]])[0].best).toBeNull();
});

it("averages only the games played", () => {
  const { played, total, season, recent } = form(games);

  expect([played, total]).toEqual([3, 4]);
  expect(season).toBeCloseTo(29.97);
  expect(recent).toBeCloseTo(29.97);
  expect(form([games[2]])).toMatchObject({ season: null, recent: null });
});

it("limits recent form to the last five games played", () => {
  const older = { ...games[0], played: { ...games[0].played!, fantasy: 10 } };
  const five = Array.from({ length: 5 }, () => games[0]);

  expect(form([...five, older])).toMatchObject({ season: 35, recent: 40 });
});
