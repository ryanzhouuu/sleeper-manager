import { describe, expect, it } from "vitest";
import setupFixture from "@/test/fixtures/trade-setup.json";
import {
  canFind,
  chooseOpponent,
  chooseSearcher,
  emptyFinder,
  finderForm,
  findIssue,
  sameSearch,
  togglePick,
  toggleProtected,
} from "./finder-draft";
import { parseTradeSetup, type TradeSetup } from "./trade";

const setup: TradeSetup = {
  ...parseTradeSetup(setupFixture),
  me: 6,
  week: 10,
  last_start_week: 21,
  teams: [
    team(6, ["a", "b", "c", "d", "e"]),
    team(3, ["x", "y", "z", "w"]),
    team(7, ["p"]),
  ],
};

function team(roster_id: number, ids: string[]) {
  return {
    roster_id,
    name: `Team ${roster_id}`,
    players: ids.map((id) => ({
      id,
      name: `Player ${id}`,
      positions: ["PG"],
      nba_team: "DEN",
      injury_status: null,
      reserve: false,
    })),
  };
}

const initial = emptyFinder(setup);

describe("canFind", () => {
  it("needs at least one player", () => {
    expect(canFind(initial, setup)).toBe(false);
    expect(canFind({ ...initial, give: ["a"] }, setup)).toBe(true);
    expect(canFind({ ...initial, their_roster_id: 3, get: ["x"] }, setup)).toBe(
      true,
    );
  });

  it.each([
    [{ give: ["a"], protected: ["a"] }, "keep"],
    [{ give: ["a", "b", "c", "d"] }, "3"],
    [{ get: ["x"] }, "team"],
    [{ give: ["x"] }, "Rosters changed"],
    [{ give: ["a"], protected: ["gone"] }, "Rosters changed"],
    [{ give: ["a"], their_roster_id: 3, get: ["p"] }, "Rosters changed"],
    [{ give: ["a"], their_roster_id: 6 }, "different"],
    [{ give: ["a"], their_roster_id: 99 }, "different"],
    [{ give: ["a"], start_week: 10 }, "week"],
    [{ give: ["a"], start_week: 22 }, "week"],
  ])("explains why %o cannot be searched", (change, reason) => {
    const draft = { ...initial, ...change };

    expect(canFind(draft, setup)).toBe(false);
    expect(findIssue(draft, setup)).toContain(reason);
  });

  it("stops searching once no start week remains", () => {
    const late = { ...setup, week: 21 };

    expect(canFind({ ...emptyFinder(late), give: ["a"] }, late)).toBe(false);
  });
});

describe("search edits", () => {
  it("starts from the visitor's team and leaves out the owner's", () => {
    expect(initial).not.toHaveProperty("my_roster_id");
    expect(emptyFinder({ ...setup, you: 3 }).my_roster_id).toBe(3);
    expect(initial).toMatchObject({
      their_roster_id: null,
      start_week: 11,
      expand: true,
      favor_recent: false,
    });
  });

  it("clears only the side whose team changed", () => {
    const draft = {
      ...initial,
      their_roster_id: 3,
      give: ["a"],
      get: ["x"],
      expand: false,
      favor_recent: true,
      protected: ["b"],
    };

    expect(chooseOpponent(draft, 7)).toMatchObject({
      their_roster_id: 7,
      give: ["a"],
      get: [],
      expand: false,
      favor_recent: true,
      protected: ["b"],
    });
    expect(chooseOpponent(draft, null).get).toEqual([]);
    expect(chooseSearcher(draft, setup, 7)).toMatchObject({
      my_roster_id: 7,
      their_roster_id: 3,
      give: [],
      get: ["x"],
      expand: false,
      favor_recent: true,
      protected: [],
    });
  });

  it("opens the search to any team when the opponent becomes the searcher", () => {
    const draft = { ...initial, their_roster_id: 3, get: ["x"] };

    expect(chooseSearcher(draft, setup, 3)).toMatchObject({
      my_roster_id: 3,
      their_roster_id: null,
      get: [],
    });
  });

  it("holds three players a side and never one that is protected", () => {
    const picked = ["a", "b", "c", "d"].reduce(
      (draft, id) => togglePick(draft, "give", id),
      toggleProtected(initial, "a"),
    );

    expect(picked.give).toEqual(["a", "b", "c"]);
    expect(picked.protected).toEqual([]);
    expect(toggleProtected(picked, "a").protected).toEqual([]);
    expect(toggleProtected(picked, "d").protected).toEqual(["d"]);
    expect(togglePick(picked, "give", "b").give).toEqual(["a", "c"]);
  });

  it("keeps the settings when the form starts over", () => {
    const settings = { expand: false, favor_recent: true };

    expect(emptyFinder(setup, { ...initial, ...settings })).toEqual({
      ...initial,
      ...settings,
    });
  });
});

describe("finderForm", () => {
  it("sends only public fields, with an unpicked side open", () => {
    const form = finderForm({
      ...initial,
      give: ["a", "b"],
      protected: ["c"],
      expand: false,
      favor_recent: true,
    });

    expect(Object.fromEntries(form)).toEqual({
      mode: "finder",
      give: "a,b",
      get: "",
      expand_give: "false",
      expand_get: "true",
      protected: "c",
      favor_recent: "true",
      start_week: "11",
    });
  });

  it("names the teams when they are chosen", () => {
    const form = finderForm({
      ...initial,
      my_roster_id: 7,
      their_roster_id: 3,
      get: ["x"],
    });

    expect(form.get("my_roster_id")).toBe("7");
    expect(form.get("their_roster_id")).toBe("3");
    expect(form.get("expand_get")).toBe("true");
    expect(form.get("expand_give")).toBe("true");
  });

  it("opens both picked sides from one setting unless a side is full", () => {
    const form = finderForm({ ...initial, give: ["a", "b", "c"], get: ["x"] });

    expect(form.get("expand_give")).toBe("false");
    expect(form.get("expand_get")).toBe("true");
  });
});

it("ignores pick order when comparing searches", () => {
  const draft = { ...initial, give: ["a", "b"], protected: ["c", "d"] };

  expect(
    sameSearch(draft, { ...draft, give: ["b", "a"], protected: ["d", "c"] }),
  ).toBe(true);
  expect(sameSearch(draft, { ...draft, expand: false })).toBe(false);
  expect(sameSearch(draft, { ...draft, favor_recent: true })).toBe(false);
  expect(sameSearch(draft, { ...draft, their_roster_id: 3 })).toBe(false);
});
