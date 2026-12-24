import { afterEach, beforeEach, expect, it, vi } from "vitest";
import fixture from "@/test/fixtures/trade-setup.json";
import { parseTradeSetup } from "./trade";
import { draftForTeam, emptyDraft, firstTeam } from "./trade-draft";
import { saveTeam, TEAM_KEY, withSavedTeam } from "./your-team";

const setup = parseTradeSetup(fixture);
let stored: Map<string, string>;

beforeEach(() => {
  stored = new Map();
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => stored.get(key) ?? null,
    setItem: (key: string, value: string) => stored.set(key, value),
    removeItem: (key: string) => stored.delete(key),
  });
});
afterEach(() => vi.unstubAllGlobals());

it("remembers a team and forgets a cleared one", () => {
  saveTeam(3);
  expect(withSavedTeam(setup).you).toBe(3);
  saveTeam(undefined);
  expect(withSavedTeam(setup).you).toBeUndefined();
});

it("ignores a saved team that is not in the league", () => {
  stored.set(TEAM_KEY, "99");
  expect(withSavedTeam(setup).you).toBeUndefined();
});

it("works when storage is blocked", () => {
  vi.stubGlobal("localStorage", undefined);
  expect(() => saveTeam(3)).not.toThrow();
  expect(withSavedTeam(setup)).toEqual(setup);
});

it("starts an offer from the picked team and names it in the request", () => {
  expect(emptyDraft({ ...setup, you: 3 })).toMatchObject({
    my_roster_id: 3,
    their_roster_id: 6,
  });
  expect(emptyDraft({ ...setup, you: 6 })).not.toHaveProperty("my_roster_id");
});

it("moves a new team into an untouched offer but keeps picked players", () => {
  const mine = { ...setup, you: 3 };
  const blank = { ...emptyDraft(setup), start_week: 13 };
  const picked = { ...blank, give: ["a"] };

  expect(draftForTeam(blank, mine)).toMatchObject({
    my_roster_id: 3,
    their_roster_id: 6,
    start_week: 13,
  });
  expect(draftForTeam(picked, mine)).toBe(picked);
});

it("keeps the other team when it is still a different one", () => {
  const larger = {
    ...setup,
    teams: [...setup.teams, { roster_id: 7, name: "Third", players: [] }],
  };
  const draft = { ...emptyDraft(larger), their_roster_id: 7 };
  const next = draftForTeam(draft, { ...larger, you: 3 });

  if ("sides" in next) throw new Error("Expected a two-team offer");
  expect(firstTeam(next, larger)).toBe(3);
  expect(next.their_roster_id).toBe(7);
});
