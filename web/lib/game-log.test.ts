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

it.each<[Parameters<typeof tone>[0], number[][]]>([
  [
    "fantasy",
    [
      [-2, 19.9],
      [20, 29.9],
      [30, 39.9],
      [40, 49.9],
      [50, 90],
    ],
  ],
  [
    "min",
    [
      [1, 14],
      [15, 24],
      [25, 29],
      [30, 34],
      [35, 53],
    ],
  ],
  [
    "pts",
    [
      [0, 9],
      [10, 14],
      [15, 24],
      [25, 29],
      [30, 60],
    ],
  ],
  [
    "reb",
    [
      [0, 2],
      [3, 4],
      [5, 7],
      [8, 9],
      [10, 20],
    ],
  ],
  [
    "ast",
    [
      [0, 1],
      [2, 3],
      [4, 5],
      [6, 7],
      [8, 20],
    ],
  ],
  ["stl", [[], [0], [1], [2], [3, 6]]],
  ["blk", [[], [0], [1], [2], [3, 6]]],
  ["to", [[4, 9], [3], [2], [1], [0]]],
  ["tpm", [[0], [1], [2], [3, 4], [5, 9]]],
])("rates each %s value within its own bounds", (stat, ranges) => {
  const names = ["poor", "fair", "good", "great", "elite"];

  ranges.forEach((values, index) =>
    values.forEach((value) => expect(tone(stat, value)).toBe(names[index])),
  );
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
