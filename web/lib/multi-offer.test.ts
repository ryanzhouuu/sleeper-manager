import { expect, it } from "vitest";
import fixture from "@/test/fixtures/trade-setup.json";
import {
  addTeam,
  currentMulti,
  exchangeIssue,
  removeTeam,
  routePlayer,
  sendPlayer,
} from "./multi-offer";
import type { TradeDraft } from "./trade";

const setup = {
  ...fixture,
  status: "trade_setup" as const,
  you: fixture.me,
  teams: [
    ...fixture.teams,
    {
      roster_id: 7,
      name: "Third",
      players: [{ ...fixture.teams[0].players[0], id: "z", name: "Center" }],
    },
    {
      roster_id: 8,
      name: "Fourth",
      players: [{ ...fixture.teams[0].players[0], id: "w", name: "Wing" }],
    },
  ],
};
const pair: TradeDraft = {
  their_roster_id: 3,
  give: ["a"],
  get: ["x"],
  returns: { x: "2027-01-02" },
  my_drops: [],
  their_drops: [],
  start_week: 11,
};
const expanded = addTeam(pair, setup, 7);
const cycle = routePlayer(routePlayer(expanded, "a", 6, 7), "z", 7, 3);

it("keeps the two original destinations until explicitly rerouted", () => {
  expect(removeTeam(expanded, setup, 7)).toEqual(pair);
  expect(exchangeIssue(expanded.sides)).toMatch(/send and receive/);
  const pending = routePlayer(expanded, "z", 7, null);
  expect(exchangeIssue(pending.sides)).toMatch(/destination/);
  expect(routePlayer(pending, "z", null, null)).toEqual(expanded);
  expect(cycle.sides.map((s) => s.get)).toEqual([["x"], ["z"], ["a"]]);
  expect(exchangeIssue(cycle.sides)).toBeNull();
});

it("routes different players from one team to different recipients", () => {
  const four = addTeam(cycle, setup, 8);
  const split = routePlayer(routePlayer(four, "b", 6, 8), "w", 8, 7);
  expect(exchangeIssue(split.sides)).toBeNull();
  expect(split.sides[2].get).toEqual(["a", "w"]);
  expect(removeTeam(split, setup, 8)).toEqual(cycle);
  expect(removeTeam(cycle, setup, 6)).toMatchObject({
    my_roster_id: 3,
    their_roster_id: 7,
    give: [],
    get: ["z"],
  });
});

it("removes stale routes from both teams and clears obsolete drops on edits", () => {
  const saved = structuredClone(cycle);
  saved.sides[0].drops = ["b"];
  saved.returns.z = "2027-01-09";
  expect(currentMulti(saved, setup)).toEqual(saved);
  const fresh = currentMulti(saved, fixtureAsSetup());
  expect(fresh.sides[2].give).toEqual([]);
  expect(fresh.sides[1].get).toEqual([]);
  expect(fresh.returns).toEqual(pair.returns);
  expect(routePlayer(saved, "x", 3, 7).sides[0].drops).toEqual([]);
});

function fixtureAsSetup() {
  return {
    ...setup,
    teams: setup.teams.map((t) =>
      t.roster_id === 7 ? { ...t, players: [] } : t,
    ),
  };
}

it("blocks invalid or disconnected exchanges", () => {
  const [a, b, c] = cycle.sides;
  for (const sides of [
    [a, b, b],
    [a, b, { ...c, drops: ["a"] }],
    [a, b, { ...c, get: ["z"] }],
    [a, b, { ...c, get: ["a", "x"] }],
    [a, b, { ...c, give: Array.from({ length: 9 }, (_, i) => String(i)) }],
    [
      ...cycle.sides,
      { roster_id: 8, give: ["v"], get: ["u"], drops: [] },
      { roster_id: 9, give: ["u"], get: ["v"], drops: [] },
    ],
  ]) {
    expect(exchangeIssue(sides)).not.toBeNull();
  }
});

it("sends a player to the only other team, or asks when there are more", () => {
  const side = (roster_id: number) => ({
    roster_id,
    give: [],
    get: [],
    drops: [],
  });
  const two = { sides: [side(6), side(3)] };
  const three = { sides: [...two.sides, side(7)] };

  expect(sendPlayer(two, "a", 6)).toEqual(routePlayer(two, "a", 6, 3));
  expect(sendPlayer(three, "a", 6)).toEqual(routePlayer(three, "a", 6, null));
});
