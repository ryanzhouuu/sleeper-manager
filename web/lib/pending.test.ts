import { afterEach, describe, expect, it, vi } from "vitest";
import setupFixture from "@/test/fixtures/trade-setup.json";
import { COMMISSIONER_SETUP, LATER, PENDING_SETUP, SWAP } from "@/test/pending";
import {
  countedTrades,
  pendingStatus,
  sameTrades,
  savedPending,
  savePending,
  shownSetup,
} from "./pending";
import { parseTradeSetup, type TradeSetup } from "./trade";

const setup = parseTradeSetup(PENDING_SETUP);

afterEach(() => vi.unstubAllGlobals());

function rosters({ teams }: TradeSetup) {
  return Object.fromEntries(
    teams.map((team) => [team.roster_id, team.players.map((p) => p.id)]),
  );
}

function player(shown: TradeSetup, id: string) {
  return shown.teams.flatMap((t) => t.players).find((p) => p.id === id);
}

describe("pendingStatus", () => {
  it("says how many trades the start week counts", () => {
    expect(pendingStatus(setup, 13, true)).toBe("2 pending trades counted");
    expect(pendingStatus(setup, 12, true)).toBe(
      "1 of 2 pending trades counted",
    );
    expect(pendingStatus(setup, 10, true)).toBe(
      "2 pending trades, not counted",
    );
  });

  it("says when the switch leaves them out", () => {
    expect(pendingStatus(setup, 13, false)).toBe(
      "2 pending trades, not counted",
    );
  });

  it("includes the commissioner's trades that no longer work", () => {
    const own = parseTradeSetup(COMMISSIONER_SETUP);
    own.pending.trades = own.pending.trades.slice(0, 1);

    expect(pendingStatus(own, 13, true)).toBe("1 of 2 pending trades counted");
    own.pending.trades = [];
    own.pending.entries = own.pending.entries!.slice(0, 1);
    expect(pendingStatus(own, 13, true)).toBe("1 pending trade, not counted");
    own.pending.entries = [];
    expect(pendingStatus(own, 13, true)).toBe("no pending trades");
  });
});

describe("shownSetup", () => {
  it("is the setup itself when switched off", () => {
    expect(shownSetup(setup, 12, false)).toBe(setup);
  });

  it("uses the latest rosters at or before the start week", () => {
    expect(rosters(shownSetup(setup, 10, true))).toEqual(rosters(setup));
    expect(rosters(shownSetup(setup, 11, true))).toEqual({
      6: ["a", "x", "c"],
      3: ["y", "b"],
    });
    expect(shownSetup(setup, 12, true).teams).toEqual(
      shownSetup(setup, 11, true).teams,
    );
    expect(rosters(shownSetup(setup, 14, true))).toEqual({
      6: ["a", "x", "y"],
      3: ["b"],
    });
  });

  it("keeps teams that no trade changes", () => {
    const partial = parseTradeSetup({
      ...PENDING_SETUP,
      pending: {
        trades: [SWAP],
        rosters: [
          { week: 11, teams: [PENDING_SETUP.pending.rosters[0].teams[0]] },
        ],
      },
    });

    expect(shownSetup(partial, 11, true).teams[1]).toEqual(partial.teams[1]);
  });

  it("marks players who moved and players in later trades", () => {
    const shown = shownSetup(setup, 12, true);

    expect(player(shown, "x")).toMatchObject({ pending: true });
    expect(player(shown, "a")).not.toHaveProperty("pending");
    expect(player(shown, "y")).toMatchObject({ leaving: 13 });
    expect(player(shown, "c")).toMatchObject({ leaving: 13 });
    expect(player(shown, "x")).not.toHaveProperty("leaving");
    expect(player(shownSetup(setup, 13, true), "y")).not.toHaveProperty(
      "leaving",
    );
  });

  it("names the first week a stacked player leaves", () => {
    const back = {
      id: "back",
      week: 14,
      sides: [
        { roster_id: 6, give: ["y"], get: [], drops: [] },
        { roster_id: 3, give: [], get: ["y"], drops: [] },
      ],
      names: { y: "No Estimate" },
    };
    const stacked = parseTradeSetup({
      ...PENDING_SETUP,
      pending: { ...PENDING_SETUP.pending, trades: [LATER, back] },
    });

    expect(player(shownSetup(stacked, 11, true), "y")?.leaving).toBe(13);
    expect(player(shownSetup(stacked, 13, true), "y")?.leaving).toBe(14);
  });
});

describe("countedTrades", () => {
  it("respects the switch and the start week", () => {
    const ids = (week: number, on = true) =>
      countedTrades(setup, week, on).map(({ id }) => id);

    expect(ids(10)).toEqual([]);
    expect(ids(12)).toEqual(["swap"]);
    expect(ids(13)).toEqual(["swap", "later"]);
    expect(ids(13, false)).toEqual([]);
  });
});

describe("sameTrades", () => {
  it("ignores order and nothing else", () => {
    const changed = (change: object) => [{ ...SWAP, ...change }];
    const [first, second] = SWAP.sides;

    expect(sameTrades([SWAP, LATER], [LATER, SWAP])).toBe(true);
    expect(sameTrades([], [])).toBe(true);
    expect(sameTrades([SWAP], [])).toBe(false);
    expect(sameTrades([SWAP], changed({ week: 12 }))).toBe(false);
    expect(sameTrades([SWAP], changed({ id: "other" }))).toBe(false);
    expect(
      sameTrades([SWAP], changed({ sides: [{ ...first, get: [] }, second] })),
    ).toBe(false);
    expect(
      sameTrades(
        [SWAP],
        changed({ sides: [{ ...first, drops: ["c"] }, second] }),
      ),
    ).toBe(false);
  });
});

describe("the remembered switch", () => {
  it("starts on and keeps a choice", () => {
    const store = new Map<string, string>();
    vi.stubGlobal("localStorage", {
      getItem: (key: string) => store.get(key) ?? null,
      setItem: (key: string, value: string) => store.set(key, value),
    });

    expect(savedPending()).toBe(true);
    savePending(false);
    expect(store.get("trade-pending")).toBe("false");
    expect(savedPending()).toBe(false);
    savePending(true);
    expect(savedPending()).toBe(true);
  });

  it("works without storage", () => {
    const blocked = () => {
      throw new Error("blocked");
    };
    vi.stubGlobal("localStorage", { getItem: blocked, setItem: blocked });

    expect(savedPending()).toBe(true);
    expect(() => savePending(false)).not.toThrow();
  });
});

describe("pending trades in the setup", () => {
  it.each([PENDING_SETUP, COMMISSIONER_SETUP, setupFixture])(
    "reads the same after being passed on: %#",
    (document) => {
      const once = parseTradeSetup(document);

      expect(parseTradeSetup(JSON.parse(JSON.stringify(once)))).toEqual(once);
    },
  );

  it("shows entries only when the Worker sent them", () => {
    expect(setup.pending).not.toHaveProperty("entries");
    expect(setup.pending).not.toHaveProperty("active_limit");
    expect(parseTradeSetup(COMMISSIONER_SETUP).pending).toMatchObject({
      entries: [{ id: "swap", problem: null }, { id: "later" }],
      active_limit: 3,
    });
  });

  it("reads a setup from before pending trades", () => {
    const { pending, ...older } = setupFixture;

    expect(pending).toBeDefined();
    expect(parseTradeSetup(older).pending).toEqual({ trades: [], rosters: [] });
  });

  it.each([
    { week: "11" },
    { sides: [SWAP.sides[0]] },
    { sides: [{ ...SWAP.sides[0], give: [4] }, SWAP.sides[1]] },
    { names: {} },
    { id: null },
  ])("rejects a malformed trade: %o", (damage) => {
    const pending = {
      ...PENDING_SETUP.pending,
      trades: [{ ...SWAP, ...damage }],
    };

    expect(() => parseTradeSetup({ ...PENDING_SETUP, pending })).toThrow();
  });
});
