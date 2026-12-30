import { expect, it } from "vitest";
import setupFixture from "@/test/fixtures/trade-setup.json";
import tradesFixture from "@/test/fixtures/trades.json";
import { SAVED_SWAP, SWAP } from "@/test/pending";
import { parseTrades, parseTradeSetup } from "./trade";
import {
  chooseFirstTeam,
  chooseSecondTeam,
  currentDraft,
  emptyDraft,
  findAnalysis,
  firstTeam,
  signed,
  swapTeams,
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
  expect(chooseSecondTeam(full, 4)).toEqual({
    ...full,
    their_roster_id: 4,
    get: [],
    their_drops: [],
    returns: { a: "2027-01-02" },
  });
});

it("changing the first team clears what came from it", () => {
  const other = chooseFirstTeam(full, setup, 4);

  expect(other).toEqual({
    ...full,
    my_roster_id: 4,
    give: [],
    my_drops: [],
    returns: { x: "2027-01-09" },
  });
  expect(firstTeam(other, setup)).toBe(4);
  expect(chooseFirstTeam(other, setup, 6)).not.toHaveProperty("my_roster_id");
});

it("swapping twice restores the offer", () => {
  const swapped = swapTeams(full, setup);

  expect(swapped).toMatchObject({
    my_roster_id: 3,
    their_roster_id: 6,
    give: ["x"],
    get: ["a"],
    my_drops: ["y"],
    their_drops: ["b"],
  });
  expect(currentDraft(swapped, setup)).toEqual(swapped);
  expect(swapTeams(swapped, setup)).toEqual(full);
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
  const { request } = analyses[2];

  expect(findAnalysis(analyses, request, setup, [])?.id).toBe("gone1");
  expect(findAnalysis(analyses, full, setup, [])).toBeUndefined();
  expect(
    findAnalysis(analyses, { ...request, my_roster_id: 4 }, setup, []),
  ).toBeUndefined();
});

it("matches only an analysis that counted the same pending trades", () => {
  const { request } = analyses[2];
  const saved = [
    { ...analyses[2], request: { ...request, pending: [SAVED_SWAP] } },
  ];

  expect(findAnalysis(saved, request, setup, [SWAP])?.id).toBe("gone1");
  expect(findAnalysis(saved, request, setup, [])).toBeUndefined();
  expect(
    findAnalysis(saved, request, setup, [{ ...SWAP, week: 12 }]),
  ).toBeUndefined();
  expect(findAnalysis(analyses, request, setup, [SWAP])).toBeUndefined();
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

it("matches a saved offer that names the signed-in person's team", () => {
  const saved = [
    { ...analyses[2], request: { ...analyses[2].request, my_roster_id: 6 } },
  ];

  expect(findAnalysis(saved, analyses[2].request, setup, [])?.id).toBe("gone1");
});
