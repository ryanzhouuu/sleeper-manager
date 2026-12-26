/** One browser's offer: what is being built, what was analyzed, and why updates stopped. */
import type { Loaded } from "./loaded";
import type { Offer } from "./multi-offer";
import {
  isUnfinished,
  type Analysis,
  type NamedPerson,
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
  /** Everyone who has analyzed an offer, which only the commissioner sees. */
  people: NamedPerson[] | null;
  /** Whose offers are listed; empty means everyone's. */
  member: string;
  /** The selected analysis, kept when the list does not hold it. */
  opened: Analysis | null;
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
  people: null,
  member: "",
  opened: null,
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
  const { analyses, people = null } = trades.data;
  return {
    ...LOADING,
    phase: "ready",
    setup: setup.data,
    analyses,
    people,
    draft: state.draft
      ? currentDraft(state.draft, setup.data)
      : emptyDraft(setup.data),
    selectedId: analyses.find(isUnfinished)?.id ?? null,
  };
}

export function selectedAnalysis(state: TradeState): Analysis | undefined {
  const { analyses, opened, selectedId } = state;
  return [...analyses, ...(opened ? [opened] : [])].find(
    ({ id }) => id === selectedId,
  );
}

/** Someone's saved offer, which the list may not hold. */
export function withOpened(state: TradeState, analysis: Analysis): TradeState {
  return {
    ...state,
    opened: analysis,
    selectedId: analysis.id,
    message: null,
    draft: state.setup
      ? currentDraft(analysis.request, state.setup)
      : state.draft,
  };
}

/** The open analysis when it is unfinished and no list will bring its result. */
export function unlisted(state: TradeState): string | null {
  const open = selectedAnalysis(state);
  return open &&
    isUnfinished(open) &&
    !state.analyses.some(({ id }) => id === open.id)
    ? open.id
    : null;
}

export function withMember(state: TradeState, member: string): TradeState {
  return { ...state, member };
}

/** A failed read keeps what is shown, and an answer about someone else is ignored. */
export function withTrades(
  state: TradeState,
  trades: Loaded<Trades>,
  member = state.member,
): TradeState {
  if (member !== state.member) return state;
  if (trades.status === "ok")
    return {
      ...state,
      analyses: trades.data.analyses,
      people: trades.data.people ?? null,
      opened: selectedAnalysis(state) ?? null,
      stopped: null,
    };
  return trades.ended || trades.refused
    ? { ...state, stopped: trades.message }
    : state;
}

/** One person's offers, or the earlier choice again when they did not load. */
export function withChosen(
  state: TradeState,
  member: string,
  previous: string,
  trades: Loaded<Trades>,
): TradeState {
  if (trades.status === "ok" || state.member !== member)
    return withTrades(state, trades, member);
  return { ...state, member: previous, message: trades.message };
}

/** The Worker answers the commissioner with everyone's offers, whoever was listed. */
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
    member: "",
    selectedId: match?.id ?? null,
    message: match
      ? null
      : "This offer is outside recent offers. Try again in a few minutes.",
  };
}
