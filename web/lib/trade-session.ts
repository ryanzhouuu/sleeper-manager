/** One browser's offer: what is being built, what was analyzed, and why updates stopped. */
import type { Loaded } from "./loaded";
import type { Offer } from "./multi-offer";
import { countedTrades, shownSetup, type PendingTrades } from "./pending";
import {
  isUnfinished,
  type Analysis,
  type NamedPerson,
  type Trades,
  type TradeSetup,
} from "./trade";
import {
  currentDraft,
  emptyDraft,
  findAnalysis,
  sameOffers,
} from "./trade-draft";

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
  /** Whether rosters include the trades still in review. */
  pending: boolean;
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
  pending: true,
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
  const loaded: TradeState = {
    ...LOADING,
    phase: "ready",
    pending: state.pending,
    setup: setup.data,
    analyses,
    people,
    selectedId: analyses.find(isUnfinished)?.id ?? null,
  };
  return withDraft(loaded, state.draft ?? emptyDraft(setup.data));
}

/** An offer keeps only players on the rosters shown for its start week. */
export function withDraft(state: TradeState, draft: Offer): TradeState {
  const { setup, pending } = state;
  if (!setup) return state;
  const shown = shownSetup(setup, draft.start_week, pending);
  return { ...state, draft: currentDraft(draft, shown), message: null };
}

export function withPending(state: TradeState, pending: boolean): TradeState {
  const next = { ...state, pending };
  return next.draft ? withDraft(next, next.draft) : next;
}

/** The commissioner's change shows at once; other members see it when they reload. */
export function withPendingSaved(
  state: TradeState,
  pending: PendingTrades,
): TradeState {
  const { setup } = state;
  return setup
    ? withPending({ ...state, setup: { ...setup, pending } }, state.pending)
    : state;
}

/** Follow what a run used, unless no trade could count in its week. */
export function withUsed(
  state: TradeState,
  week: number,
  used: boolean,
): TradeState {
  const { setup } = state;
  return setup && countedTrades(setup, week, true).length > 0
    ? withPending(state, used)
    : state;
}

/** Build on a found offer, on the rosters its search used. */
export function withEdited(
  state: TradeState,
  draft: Offer,
  used = state.pending,
): TradeState {
  const next = withDraft(withUsed(state, draft.start_week, used), draft);
  return { ...next, selectedId: null };
}

export function selectedAnalysis(state: TradeState): Analysis | undefined {
  const { analyses, opened, selectedId } = state;
  return [...analyses, ...(opened ? [opened] : [])].find(
    ({ id }) => id === selectedId,
  );
}

export function usedPending({ pending = [] }: Offer): boolean {
  return pending.length > 0;
}

/** Someone's saved offer, which the list may not hold. */
export function withOpened(state: TradeState, analysis: Analysis): TradeState {
  const { request } = analysis;
  const next = withDraft(
    withUsed(state, request.start_week, usedPending(request)),
    request,
  );
  return { ...next, opened: analysis, selectedId: analysis.id, message: null };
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
    state.setup &&
    submitted(state.setup, state.pending, draft, trades.data.analyses);
  return {
    ...next,
    member: "",
    selectedId: match?.id ?? null,
    message: match
      ? null
      : "This offer is outside recent offers. Try again in a few minutes.",
  };
}

/** The Worker may have counted other trades than the ones this page loaded. */
function submitted(
  setup: TradeSetup,
  pending: boolean,
  draft: Offer,
  analyses: Analysis[],
): Analysis | undefined {
  const counted = countedTrades(setup, draft.start_week, pending);
  return (
    findAnalysis(analyses, draft, setup, counted) ??
    sameOffers(analyses, draft, setup)[0]
  );
}
