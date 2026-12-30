import { describe, expect, it } from "vitest";
import setupFixture from "@/test/fixtures/trade-setup.json";
import tradesFixture from "@/test/fixtures/trades.json";
import { PENDING_SETUP, SAVED_SWAP } from "@/test/pending";
import type { Loaded } from "./loaded";
import { parseTrades, parseTradeSetup, type Trades } from "./trade";
import type { PendingRef } from "./pending";
import { emptyDraft } from "./trade-draft";
import {
  LOADING,
  selectedAnalysis,
  unlisted,
  withDraft,
  withEdited,
  withOpened,
  withPending,
  withPendingSaved,
  withChosen,
  withLoaded,
  withMember,
  withSubmitted,
  withTrades,
} from "./trade-session";

const setup = parseTradeSetup(setupFixture);
const trades = parseTrades(tradesFixture);
const ready = withLoaded(
  LOADING,
  { status: "ok", data: setup },
  { status: "ok", data: trades },
);
const pendingSetup = {
  status: "ok",
  data: parseTradeSetup(PENDING_SETUP),
} as const;
const stacked = withLoaded(LOADING, pendingSetup, {
  status: "ok",
  data: trades,
});
const none: Loaded<Trades> = {
  status: "ok",
  data: { ...trades, analyses: [] },
};
const ended = {
  status: "error",
  message: "Your session ended. Sign in again.",
  ended: true,
} as const;

describe("a trade session", () => {
  it("opens on an empty offer beside whatever is still running", () => {
    expect(ready).toMatchObject({
      phase: "ready",
      selectedId: "run1",
      draft: { give: [], get: [] },
      stopped: null,
    });
  });

  it("says why rosters or offers did not load", () => {
    expect(
      withLoaded(LOADING, { status: "ok", data: setup }, ended),
    ).toMatchObject({ phase: "unavailable", message: ended.message });
  });

  it("keeps earlier offers through a network problem", () => {
    const offline = withTrades(ready, { status: "error", message: "offline" });

    expect(offline).toEqual(ready);
  });

  it("stops waiting when it may not read offers, until one arrives", () => {
    const stopped = withTrades(ready, ended);

    expect(stopped).toMatchObject({
      analyses: ready.analyses,
      stopped: ended.message,
    });
    expect(
      withTrades(stopped, { status: "ok", data: trades }).stopped,
    ).toBeNull();
  });

  it("selects the submitted offer, which the Worker saves with its team", () => {
    const { request } = trades.analyses[1];
    const saved = structuredClone(trades);
    Object.assign(saved.analyses[1].request, { my_roster_id: 6 });
    const submitting = { ...ready, submitting: true, selectedId: null };

    expect(
      withSubmitted(submitting, request, { status: "ok", data: saved }),
    ).toMatchObject({ selectedId: "done1", submitting: false, message: null });
  });

  it("explains a refused offer without losing the selected one", () => {
    const { request } = trades.analyses[1];

    expect(
      withSubmitted({ ...ready, submitting: true }, request, ended),
    ).toMatchObject({
      selectedId: "run1",
      submitting: false,
      message: ended.message,
    });
  });

  it("shows one person's offers only while they are still chosen", () => {
    const chosen = withMember(ready, "m1");

    expect(chosen.member).toBe("m1");
    expect(withTrades(chosen, none, "m1").analyses).toEqual([]);
    expect(withTrades(chosen, none, "m2")).toEqual(chosen);
  });

  it("goes back to the earlier person when a choice cannot load", () => {
    const offline = { status: "error", message: "offline" } as const;
    const chosen = withMember(ready, "m1");

    expect(withChosen(chosen, "m1", "", offline)).toEqual({
      ...ready,
      message: "offline",
    });
    expect(withChosen(ready, "m1", "", offline)).toEqual(ready);
  });

  it("keeps the open analysis when a filter leaves it out of the list", () => {
    const open = { ...ready, selectedId: "done1" };

    expect(selectedAnalysis(withTrades(open, none))?.id).toBe("done1");
    expect(selectedAnalysis({ ...open, selectedId: null })).toBeUndefined();
  });

  it("returns to everyone after an analysis, as the Worker answers with everyone's", () => {
    const { request } = trades.analyses[1];

    expect(
      withSubmitted(withMember(ready, "m1"), request, {
        status: "ok",
        data: trades,
      }),
    ).toMatchObject({ member: "", analyses: trades.analyses });
  });

  it("opens someone's saved offer with its draft, wherever it is listed", () => {
    const analysis = { ...trades.analyses[1], id: "elsewhere" };
    const open = withOpened(ready, analysis);

    expect(selectedAnalysis(open)).toBe(analysis);
    expect(open.draft).toEqual(analysis.request);
    expect(unlisted(open)).toBeNull();
  });

  it("follows an open analysis itself only while no list does", () => {
    const [running] = trades.analyses;
    const open = withOpened(ready, { ...running, id: "elsewhere" });

    expect(unlisted(withOpened(ready, running))).toBeNull();
    expect(unlisted(open)).toBe("elsewhere");
    expect(
      unlisted(withOpened(open, { ...trades.analyses[1], id: "elsewhere" })),
    ).toBeNull();
  });
});

describe("switching pending trades", () => {
  const [, offer] = trades.analyses;
  const loaded = { status: "ok", data: trades } as const;
  const picked = withDraft(stacked, {
    ...emptyDraft(pendingSetup.data),
    give: ["a", "x"],
    get: ["b"],
  });

  it("shows a saved trade at once, and drops picks it moved", () => {
    const { pending } = pendingSetup.data;
    const draft = { ...emptyDraft(setup), give: ["a", "b"], get: ["y"] };
    const before = withDraft(ready, draft);

    const after = withPendingSaved(before, pending);

    expect(after.setup?.pending).toEqual(pending);
    expect(after.draft).toMatchObject({ give: ["a"], get: ["y"] });
  });

  it("starts on, with the arriving player on offer", () => {
    expect(stacked.pending).toBe(true);
    expect(picked.draft).toMatchObject({ give: ["a", "x"], get: ["b"] });
  });

  it("drops players who are not on the rosters it shows", () => {
    expect(withPending(picked, false)).toMatchObject({
      pending: false,
      draft: { give: ["a"], get: [] },
    });
  });

  it("keeps an arriving player when rosters reload", () => {
    const off = withPending(picked, false);

    expect(withLoaded(picked, pendingSetup, loaded).draft).toEqual(
      picked.draft,
    );
    expect(withLoaded(off, pendingSetup, loaded).pending).toBe(false);
  });

  it("drops an arriving player when the trade starts before he arrives", () => {
    const later = parseTradeSetup({
      ...PENDING_SETUP,
      pending: {
        trades: [{ ...PENDING_SETUP.pending.trades[0], week: 12 }],
        rosters: [{ ...PENDING_SETUP.pending.rosters[0], week: 12 }],
      },
    });
    const state = { ...stacked, setup: later };
    const draft = { ...picked.draft!, start_week: 12 };

    expect(withDraft(state, draft).draft).toMatchObject({ give: ["a", "x"] });
    expect(withDraft(state, { ...draft, start_week: 11 }).draft).toMatchObject({
      give: ["a"],
      get: [],
    });
  });

  it("follows an opened offer when its week has pending trades", () => {
    const at = (start_week: number, pending?: PendingRef[]) => ({
      ...offer,
      request: {
        ...offer.request,
        start_week,
        ...(pending ? { pending } : {}),
      },
    });
    const off = withPending(stacked, false);

    expect(withOpened(off, at(11, [SAVED_SWAP])).pending).toBe(true);
    expect(withOpened(stacked, at(11)).pending).toBe(false);
    expect(withOpened(ready, at(11)).pending).toBe(true);
    expect(withOpened(stacked, at(10)).pending).toBe(true);
  });

  it("edits a found offer on the rosters its search used", () => {
    const draft = { ...picked.draft!, give: ["a"], get: ["b"] };
    const off = withPending(stacked, false);

    expect(withEdited(off, draft, true)).toMatchObject({
      pending: true,
      selectedId: null,
      draft: { give: ["a"], get: ["b"] },
    });
    expect(withEdited(stacked, draft, false).pending).toBe(false);
    expect(withEdited(off, draft).pending).toBe(false);
  });

  it("finds a submitted offer though the list of trades has changed", () => {
    const { request } = offer;
    const pending = [{ ...SAVED_SWAP, id: "new" }];
    const answer = {
      ...trades,
      analyses: [{ ...offer, request: { ...request, pending } }],
    };

    expect(
      withSubmitted(stacked, request, { status: "ok", data: answer }),
    ).toMatchObject({ selectedId: "done1", message: null });
  });
});
