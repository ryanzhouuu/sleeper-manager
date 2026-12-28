import { describe, expect, it } from "vitest";
import fixture from "@/test/fixtures/trade-setup.json";
import { cueOf, cuesIn } from "./cue";
import { parseTradeSetup } from "./trade";

const { teams } = parseTradeSetup(fixture);
const [luka] = teams[0].players;

describe("a player's cue", () => {
  it("marks untouchable players and nobody else", () => {
    expect(cueOf({ ...luka, untouchable: true })).toBe("untouchable");
    expect(cueOf(luka)).toBeNull();
    expect(cueOf(undefined)).toBeNull();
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
