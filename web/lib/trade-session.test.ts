import { describe, expect, it } from "vitest";
import setupFixture from "@/test/fixtures/trade-setup.json";
import tradesFixture from "@/test/fixtures/trades.json";
import { parseTrades, parseTradeSetup } from "./trade";
import {
  LOADING,
  withLoaded,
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
});
