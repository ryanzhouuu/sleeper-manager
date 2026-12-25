import { describe, expect, it } from "vitest";
import finderFixture from "@/test/fixtures/trade-finder.json";
import {
  choiceOf,
  groupCounts,
  groupOffers,
  locate,
  type FitFilter,
} from "./finder-groups";
import { parseFinder, type FinderResult } from "./trade-finder";

const offers = [
  { group: "A", fit: "strong" },
  { group: "B", fit: "good" },
  { group: "A", fit: "possible" },
] as const;
const { offers: real } = parseFinder(finderFixture).result as FinderResult;

describe("groupOffers", () => {
  it("keeps the server's order and shows each offer once", () => {
    const groups = groupOffers([...offers], "all");

    expect(groups.map((group) => group.length)).toEqual([2, 1]);
    expect(groups.flat()).toHaveLength(offers.length);
    expect(groups[0]).toEqual([offers[0], offers[2]]);
  });

  it("promotes the best visible offer when a filter hides the leader", () => {
    expect(groupOffers([...offers], "possible")[0][0]).toEqual(offers[2]);
    expect(groupOffers([...offers], "possible")).toHaveLength(1);
  });

  it("counts groups, not offers, under each filter", () => {
    expect(groupCounts([...offers])).toEqual({
      all: 2,
      strong: 1,
      good: 1,
      possible: 1,
    });
    expect(groupCounts([])).toEqual({
      all: 0,
      strong: 0,
      good: 0,
      possible: 0,
    });
  });
});

describe("locate", () => {
  const groups = groupOffers(real, "all");
  const chosen = groups[1][1];

  it("finds the same deal and version again", () => {
    expect(locate(groups, choiceOf(chosen))).toEqual({ group: 1, version: 1 });
  });

  it("starts at the first deal without a choice or when it is hidden", () => {
    expect(locate(groups, null)).toEqual({ group: 0, version: 0 });
    expect(locate(groups.slice(0, 1), choiceOf(chosen))).toEqual({
      group: 0,
      version: 0,
    });
    expect(locate([], choiceOf(chosen))).toBeNull();
  });

  it("moves to the visible leader when only the version is hidden", () => {
    const visible = [groups[0], groups[1].slice(0, 1)];

    expect(locate(visible, choiceOf(chosen))).toEqual({ group: 1, version: 0 });
  });

  it("tells apart offers with the same players from different teams", () => {
    const filters: FitFilter[] = ["all", "strong"];
    const keys = real.map((offer) => choiceOf(offer).key);

    expect(new Set(keys).size).toBe(real.length);
    expect(filters.map((filter) => groupOffers(real, filter).length)).toEqual([
      groups.length,
      groups.length,
    ]);
  });
});
