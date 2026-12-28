import { expect, it } from "vitest";
import setupFixture from "@/test/fixtures/trade-setup.json";
import leagueFixture from "@/test/fixtures/league-trades.json";
import { parseLeagueTrades, type Report } from "./league-trades";
import { needsValues, sortPlayers, type Sort } from "./roster-sort";
import { parseTradeSetup, type TradePlayer } from "./trade";

const player = (id: string, name: string): TradePlayer => ({
  id,
  name,
  positions: ["PG"],
  nba_team: null,
  injury_status: null,
  reserve: false,
  untouchable: false,
  on_block: false,
});
const roster = [
  player("none", "Émile"),
  player("low", "Zed"),
  player("missing", "Bob"),
  player("high", "Alan"),
];
const report: Report = {
  ...(parseLeagueTrades(leagueFixture).result as Report),
  weekly_points: { none: null, low: 40, high: 10 },
  trade_values: { none: null, low: 0, high: 45 },
};
const order = (sort: Sort, prices: Report | undefined = report) =>
  sortPlayers(roster, sort, prices).map(({ id }) => id);

it("sorts by value both ways and keeps unpriced players last", () => {
  expect(order("value_desc")).toEqual(["high", "low", "none", "missing"]);
  expect(order("value_asc")).toEqual(["low", "high", "none", "missing"]);
});

it("sorts by name both ways, reading accents as their letter", () => {
  expect(order("name_asc")).toEqual(["high", "missing", "none", "low"]);
  expect(order("name_desc")).toEqual(["low", "none", "missing", "high"]);
});

it("keeps roster order until values arrive", () => {
  expect(sortPlayers(roster, "value_desc", undefined)).toEqual(roster);
});

it("asks for new values when they are missing, old, or lack a rostered player", () => {
  const ids = setupFixture.teams.flatMap((t) => t.players.map((p) => p.id));
  const setup = (weekly_points: Record<string, number | null>) =>
    parseTradeSetup({
      ...setupFixture,
      league_report: {
        ...leagueFixture,
        result: {
          ...leagueFixture.result,
          trade_values: {
            ...leagueFixture.result.trade_values,
            ...weekly_points,
          },
          weekly_points: {
            ...leagueFixture.result.weekly_points,
            ...weekly_points,
          },
        },
      },
    });
  const complete = setup(Object.fromEntries(ids.map((id) => [id, null])));
  const saved = Date.parse(leagueFixture.saved_at);
  const hour = 60 * 60 * 1000;

  expect(needsValues(complete, saved + hour)).toBe(false);
  expect(needsValues(complete, saved + 13 * hour)).toBe(true);
  expect(needsValues(setup({}), saved + hour)).toBe(true);
  expect(needsValues(parseTradeSetup(setupFixture), saved)).toBe(true);
});
