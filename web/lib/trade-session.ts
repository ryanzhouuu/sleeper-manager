/** One browser's offer: what is being built, what was analyzed, and why updates stopped. */
import type { Loaded } from "./loaded";
import type { Offer } from "./multi-offer";
import {
  isUnfinished,
  type Analysis,
  type Trades,
  type TradeSetup,
} from "./trade";
import { currentDraft, emptyDraft, findAnalysis } from "./trade-draft";

export interface TradeState {
  phase: "loading" | "unavailable" | "ready";
  message: string | null;
  setup: TradeSetup | null;
  analyses: Analysis[];
  draft: Offer | null;
  selectedId: string | null;
  submitting: boolean;
  /** Why unfinished analyses can no longer be followed. */
  stopped: string | null;
}

export const LOADING: TradeState = {
  phase: "loading",
  message: null,
  setup: null,
  analyses: [],
  draft: null,
  selectedId: null,
  submitting: false,
  stopped: null,
};

export function withLoaded(
  state: TradeState,
  setup: Loaded<TradeSetup>,
  trades: Loaded<Trades>,
): TradeState {
  if (setup.status !== "ok")
    return { ...state, phase: "unavailable", message: setup.message };
  if (trades.status !== "ok")
    return { ...state, phase: "unavailable", message: trades.message };
  const { analyses } = trades.data;
  return {
    ...LOADING,
    phase: "ready",
    setup: setup.data,
    analyses,
    draft: state.draft
      ? currentDraft(state.draft, setup.data)
      : emptyDraft(setup.data),
    selectedId: analyses.find(isUnfinished)?.id ?? null,
  };
}

/** A failed read keeps what is shown, since the next one may succeed. */
export function withTrades(
  state: TradeState,
  trades: Loaded<Trades>,
): TradeState {
  if (trades.status === "ok")
    return { ...state, analyses: trades.data.analyses, stopped: null };
  return trades.ended || trades.refused
    ? { ...state, stopped: trades.message }
    : state;
}

export function withSubmitted(
  state: TradeState,
  draft: Offer,
  trades: Loaded<Trades>,
): TradeState {
  const next = { ...withTrades(state, trades), submitting: false };
  if (trades.status === "error") return { ...next, message: trades.message };
  const match =
    state.setup && findAnalysis(trades.data.analyses, draft, state.setup);
  return {
    ...next,
    selectedId: match?.id ?? null,
    message: match
      ? null
      : "This offer is outside recent offers. Try again in a few minutes.",
  };
}
