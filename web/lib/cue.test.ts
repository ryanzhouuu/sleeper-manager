import { describe, expect, it } from "vitest";
import fixture from "@/test/fixtures/trade-setup.json";
import { PENDING_SETUP } from "@/test/pending";
import { cueOf, cuesIn, withUntouchables } from "./cue";
import { parseTradeSetup } from "./trade";

const { teams } = parseTradeSetup(fixture);
const [luka] = teams[0].players;

describe("a player's cue", () => {
  it("marks untouchable players and nobody else", () => {
    expect(cueOf({ ...luka, untouchable: true })).toBe("untouchable");
    expect(cueOf(luka)).toBeNull();
    expect(cueOf(undefined)).toBeNull();
  });

  it("marks players on the trade block unless they are untouchable", () => {
    expect(cueOf({ ...luka, on_block: true })).toBe("block");
    expect(cueOf({ ...luka, on_block: true, untouchable: true })).toBe(
      "untouchable",
    );
  });

  it("is found by id on any roster", () => {
    const marked = structuredClone(teams);
    marked[1].players[0].untouchable = true;
    const cues = cuesIn(marked);

    expect(cues("x")).toBe("untouchable");
    expect(cues("a")).toBeNull();
    expect(cues("gone")).toBeNull();
  });
});

it("saved marks replace only the signed-in person's", () => {
  const setup = parseTradeSetup(fixture);
  setup.teams[0].players[1].untouchable = true;
  setup.teams[1].players[0].untouchable = true;

  const { teams } = withUntouchables(setup, ["a", "y"]);

  expect(
    teams.map(({ players }) =>
      players.filter((p) => p.untouchable).map((p) => p.id),
    ),
  ).toEqual([["a"], ["x"]]);
});

it("saved marks reach the person's team in every version of the rosters", () => {
  const setup = parseTradeSetup(PENDING_SETUP);

  const { pending } = withUntouchables(setup, ["a"]);

  for (const { teams } of pending.rosters)
    expect(
      teams.flatMap((team) =>
        team.players.filter((p) => p.untouchable).map((p) => p.id),
      ),
    ).toEqual(["a"]);
});
