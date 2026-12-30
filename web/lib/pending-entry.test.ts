import { describe, expect, it } from "vitest";
import { COMMISSIONER_SETUP } from "@/test/pending";
import type { PendingEntry } from "./pending";
import {
  afterAnswer,
  changeTeam,
  dependents,
  editEntry,
  emptyEntry,
  entryIssue,
  entryWeeks,
  IDLE,
  rostersFor,
  teamsOverLimit,
  withEntry,
  type EntryDraft,
} from "./pending-entry";
import { parseTradeSetup, type TradeSetup } from "./trade";

const setup = parseTradeSetup(COMMISSIONER_SETUP);
const [swap, later] = setup.pending.entries!;
const { trades } = setup.pending;

function side(roster_id: number, give: string[] = [], get: string[] = []) {
  return { roster_id, give, get, drops: [] as string[] };
}

function ids(league: TradeSetup, draft: EntryDraft): string[][] {
  return rostersFor(league, draft).map((team) =>
    team.players.map(({ id }) => id).sort(),
  );
}

describe("the rosters a pending trade starts from", () => {
  it("include every trade before a new one, and those in its week", () => {
    const draft = emptyEntry(setup);

    expect(draft).toEqual({ week: 10, sides: [side(6), side(3)] });
    expect(ids(setup, draft)).toEqual([
      ["a", "b", "c"],
      ["x", "y"],
    ]);
    expect(ids(setup, { ...draft, week: 11 })).toEqual([
      ["a", "c", "x"],
      ["b", "y"],
    ]);
    expect(ids(setup, { ...draft, week: 13 })).toEqual([
      ["a", "x", "y"],
      ["b"],
    ]);
  });

  it("leave out the edited trade and everything after it", () => {
    expect(ids(setup, editEntry(setup, swap))).toEqual([
      ["a", "b", "c"],
      ["x", "y"],
    ]);
    expect(ids(setup, editEntry(setup, later))).toEqual([
      ["a", "c", "x"],
      ["b", "y"],
    ]);
  });

  it("keep an edited trade's place among those in its week", () => {
    const together = {
      ...setup,
      pending: {
        ...setup.pending,
        entries: [
          swap,
          {
            ...later,
            week: 11,
            entered_at: "2026-12-30T00:00:00.000001+00:00",
          },
        ],
      },
    };
    const [first, second] = together.pending.entries;

    expect(ids(together, editEntry(together, first))[0]).toEqual([
      "a",
      "b",
      "c",
    ]);
    expect(ids(together, editEntry(together, second))[0]).toEqual([
      "a",
      "c",
      "x",
    ]);
  });

  it("skip a trade the league page leaves out", () => {
    const broken = {
      ...setup,
      pending: { ...setup.pending, trades: [trades[1]] },
    };

    expect(ids(broken, { ...emptyEntry(broken), week: 13 })).toEqual([
      ["a", "b", "y"],
      ["x"],
    ]);
  });
});

describe("editing", () => {
  it("opens an overdue trade on the current week", () => {
    const overdue: PendingEntry = { ...swap, week: 8 };

    expect(editEntry(setup, overdue)).toMatchObject({ id: "swap", week: 10 });
    expect(entryWeeks(setup)[0]).toBe(10);
    expect(entryWeeks(setup).at(-1)).toBe(setup.last_start_week);
  });

  it("drops players who are not there in the chosen week", () => {
    const draft = {
      week: 13,
      sides: [side(6, ["y"], ["b"]), side(3, ["b"], ["y"])],
    };

    expect(withEntry(setup, draft)).toEqual(draft);
    expect(withEntry(setup, { ...draft, week: 11 }).sides).toEqual([
      side(6, [], ["b"]),
      side(3, ["b"], []),
    ]);
  });

  it("starts a changed team over", () => {
    const { sides } = changeTeam(
      { week: 10, sides: [side(6, ["a"], ["x"]), side(3, ["x"], ["a"])] },
      3,
      7,
    );

    expect(sides).toEqual([side(6), side(7)]);
  });
});

describe("what stops a save", () => {
  const issue = (...sides: EntryDraft["sides"]) =>
    entryIssue({ week: 11, sides });

  it("allows a one-way trade", () => {
    expect(issue(side(6, ["a"]), side(3, [], ["a"]))).toBeNull();
    expect(issue(side(6, ["a"], ["x"]), side(3, ["x"], ["a"]))).toBeNull();
  });

  it("names the first problem", () => {
    expect(issue(side(6, ["a"]), side(6, [], ["a"]))).toBe(
      "Choose different teams",
    );
    expect(issue(side(6, ["a"]), side(3))).toBe(
      "Choose a destination for each player",
    );
    expect(issue(side(6, ["a"]), side(3, [], ["a"]), side(7))).toBe(
      "Each team must send or receive",
    );
    expect(issue(side(6), side(3))).toBe("Each team must send or receive");
    expect(
      issue(
        side(6, ["a"]),
        side(3, [], ["a"]),
        side(7, ["m"]),
        side(8, [], ["m"]),
      ),
    ).toBe("Connect all teams in one trade");
  });
});

describe("drops", () => {
  const draft = { week: 11, sides: [side(6), side(3, ["y"])] };
  const sides = [side(6, [], ["y"]), side(3, ["y"])];

  it("are asked of teams the trade leaves over the limit", () => {
    const full = {
      ...setup,
      pending: { ...setup.pending, active_limit: 2 },
    };

    expect(teamsOverLimit(setup, { ...draft, sides })).toEqual([]);
    expect(teamsOverLimit(full, { ...draft, sides })).toEqual([6]);
    const dropped = [{ ...sides[0], drops: ["a"] }, sides[1]];
    expect(teamsOverLimit(full, { ...draft, sides: dropped })).toEqual([6]);
  });

  it("are not asked of a team that gets no bigger", () => {
    const small = { ...setup, pending: { ...setup.pending, active_limit: 1 } };
    const even = [side(6, ["a"], ["y"]), side(3, ["y"], ["a"])];

    expect(teamsOverLimit(small, { ...draft, sides: even })).toEqual([]);
  });
});

describe("trades that depend on another", () => {
  const chain = (...entries: [string, EntryDraft["sides"]][]) => {
    const listed = entries.map(([id, sides]) => ({ ...swap, id, sides }));
    return {
      ...setup,
      pending: { ...setup.pending, trades: listed, entries: listed },
    };
  };

  it("are found along the whole chain", () => {
    const league = chain(
      ["first", [side(6, ["a"]), side(3, [], ["a"])]],
      ["second", [side(3, ["a", "y"]), side(7, [], ["a", "y"])]],
      ["third", [side(7, ["y"]), side(6, [], ["y"])]],
    );

    expect(dependents(league, "first").map(({ id }) => id)).toEqual([
      "second",
      "third",
    ]);
    expect(dependents(league, "third")).toEqual([]);
  });

  it("do not include one between other players", () => {
    const league = chain(
      ["first", [side(6, ["a"]), side(3, [], ["a"])]],
      ["other", [side(3, ["y"]), side(6, [], ["y"])]],
    );

    expect(dependents(league, "first")).toEqual([]);
  });
});

it("a failed answer keeps the form, and a saved one closes it", () => {
  const busy = { ...IDLE, draft: emptyEntry(setup), saving: true };
  const failed = { status: "error", message: "Try again shortly." } as const;

  expect(afterAnswer(busy, failed)).toEqual({
    ...busy,
    saving: false,
    message: "Try again shortly.",
  });
  expect(afterAnswer(busy, { status: "ok", data: setup.pending })).toEqual(
    IDLE,
  );
});
