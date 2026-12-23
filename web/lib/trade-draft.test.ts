import { expect, it } from "vitest";
import setupFixture from "@/test/fixtures/trade-setup.json";
import tradesFixture from "@/test/fixtures/trades.json";
import { parseTrades, parseTradeSetup } from "./trade";
import {
  chooseTeam,
  currentDraft,
  emptyDraft,
  findAnalysis,
  signed,
  togglePlayer,
} from "./trade-draft";

const setup = parseTradeSetup(setupFixture);
const { analyses } = parseTrades(tradesFixture);
const full = {
  ...emptyDraft(setup),
  give: ["a"],
  get: ["x"],
  my_drops: ["b"],
  their_drops: ["y"],
  returns: { a: "2027-01-02", x: "2027-01-09" },
};

it("starts with the first other team and next week", () => {
  expect(emptyDraft(setup)).toMatchObject({
    their_roster_id: 3,
    start_week: 11,
    give: [],
  });
});

it("changing the other team clears what came from it", () => {
  expect(chooseTeam(full, 4)).toEqual({
    ...full,
    their_roster_id: 4,
    get: [],
    their_drops: [],
    returns: { a: "2027-01-02" },
  });
});

it("toggles a player and forgets drops named for the earlier trade", () => {
  expect(togglePlayer(full, "give", "b")).toMatchObject({
    give: ["a", "b"],
    my_drops: [],
    their_drops: [],
  });
  expect(togglePlayer(full, "give", "a").give).toEqual([]);
});

it("drops players who left when rosters are reloaded", () => {
  const moved = structuredClone(setup);
  moved.teams[1].players = moved.teams[1].players.filter(
    ({ id }) => id !== "x",
  );

  expect(currentDraft(full, moved)).toMatchObject({
    give: ["a"],
    get: [],
    returns: { a: "2027-01-02" },
  });
});

it("finds the saved analysis for a draft", () => {
  expect(findAnalysis(analyses, analyses[2].request)?.id).toBe("gone1");
  expect(findAnalysis(analyses, full)).toBeUndefined();
});

it("keeps small projected changes visible without signing zero", () => {
  expect([3.4, -6.2, 0.4, -0.4, 0, -0, 3].map(signed)).toEqual([
    "+3.4",
    "−6.2",
    "+0.4",
    "−0.4",
    "0.0",
    "0.0",
    "+3.0",
  ]);
});
