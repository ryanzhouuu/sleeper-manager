import { describe, expect, it } from "vitest";
import setupFixture from "@/test/fixtures/trade-setup.json";
import {
  canFind,
  chooseOpponent,
  chooseSearcher,
  emptyFinder,
  finderForm,
  findIssue,
  rememberLimit,
  sameSearch,
  togglePick,
  usableSearch,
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
      untouchable: false,
      on_block: false,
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
    [{ give: ["a", "b", "c", "d"] }, "3"],
    [{ get: ["x"] }, "team"],
    [{ give: ["x"] }, "Rosters changed"],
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

  it.each([
    ["e", { give: ["e"] }],
    ["x", { give: ["a"], their_roster_id: 3, get: ["x"] }],
  ])("refuses %s once he is untouchable", (id, change) => {
    const marked = structuredClone(setup);
    for (const { players } of marked.teams)
      for (const player of players) player.untouchable = player.id === id;
    const draft = { ...initial, ...change };

    expect(findIssue(draft, setup)).toBeNull();
    expect(findIssue(draft, marked)).toBe(
      "untouchable players cannot be picked",
    );
  });

  it("stops searching once no start week remains", () => {
    const late = { ...setup, week: 21 };

    expect(canFind({ ...emptyFinder(late), give: ["a"] }, late)).toBe(false);
  });
});

describe("search edits", () => {
  it("starts from the signed-in team and leaves it out", () => {
    expect(initial).not.toHaveProperty("my_roster_id");
    expect(initial).toMatchObject({
      their_roster_id: null,
      start_week: 11,
      expand: true,
      favor_recent: false,
      on_block_only: false,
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
    };

    expect(chooseOpponent(draft, 7)).toMatchObject({
      their_roster_id: 7,
      give: ["a"],
      get: [],
      expand: false,
      favor_recent: true,
    });
    expect(chooseOpponent(draft, null).get).toEqual([]);
    expect(chooseSearcher(draft, setup, 7)).toMatchObject({
      my_roster_id: 7,
      their_roster_id: 3,
      give: [],
      get: ["x"],
      expand: false,
      favor_recent: true,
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

  it("holds three players a side", () => {
    const picked = ["a", "b", "c", "d"].reduce(
      (draft, id) => togglePick(draft, "give", id),
      initial,
    );

    expect(picked.give).toEqual(["a", "b", "c"]);
    expect(togglePick(picked, "give", "b").give).toEqual(["a", "c"]);
  });

  it("keeps the settings when the form starts over", () => {
    const settings = {
      expand: false,
      favor_recent: true,
      on_block_only: true,
    };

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
      expand: false,
      favor_recent: true,
    });

    expect(Object.fromEntries(form)).toEqual({
      mode: "finder",
      give: "a,b",
      get: "",
      expand_give: "false",
      expand_get: "true",
      favor_recent: "true",
      on_block_only: "false",
      start_week: "11",
      pending: "false",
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

it("sends whether to use pending trades, and keeps that across teams", () => {
  const pending = { ...initial, give: ["a"], pending: true };

  expect(finderForm(pending).get("pending")).toBe("true");
  expect(finderForm({ ...pending, pending: false }).get("pending")).toBe(
    "false",
  );
  expect(chooseSearcher(pending, setup, 7).pending).toBe(true);
});

describe("limiting a search to the trade block", () => {
  const limited = { ...initial, give: ["a"], on_block_only: true };
  const without = { ...setup, trade_block: false };

  it("is sent, and survives choosing other teams", () => {
    expect(finderForm(limited).get("on_block_only")).toBe("true");
    expect(chooseSearcher(limited, setup, 7).on_block_only).toBe(true);
    expect(chooseOpponent(limited, 3).on_block_only).toBe(true);
  });

  it("is left out while Sleeper's trade block is unavailable", () => {
    expect(usableSearch(limited, setup)).toEqual(limited);
    expect(usableSearch(limited, without)).toEqual({
      ...limited,
      on_block_only: false,
    });
  });

  it("is remembered through edits made while it is unavailable", () => {
    const edited = { ...usableSearch(limited, without), give: ["b"] };

    expect(rememberLimit(edited, limited, without)).toEqual({
      ...limited,
      give: ["b"],
    });
    expect(
      rememberLimit({ ...limited, on_block_only: false }, limited, setup),
    ).toMatchObject({ on_block_only: false });
  });
});

it("ignores pick order when comparing searches", () => {
  const draft = { ...initial, give: ["a", "b"] };

  expect(sameSearch(draft, { ...draft, give: ["b", "a"] })).toBe(true);
  expect(sameSearch(draft, { ...draft, expand: false })).toBe(false);
  expect(sameSearch(draft, { ...draft, favor_recent: true })).toBe(false);
  expect(sameSearch(draft, { ...draft, on_block_only: true })).toBe(false);
  expect(sameSearch(draft, { ...draft, pending: true })).toBe(false);
  expect(sameSearch(draft, { ...draft, their_roster_id: 3 })).toBe(false);
});
