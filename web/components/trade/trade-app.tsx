"use client";

/** Owns the offer being built and follows its analysis until it finishes. */
import { useCallback, useEffect, useState } from "react";
import type { Offer } from "@/lib/multi-offer";
import type { SavedReport } from "@/lib/league-trades";
import {
  isUnfinished,
  type Analysis,
  type Trades,
  type TradeSetup,
} from "@/lib/trade";
import {
  fetchSetup,
  fetchTrades,
  signIn,
  submitTrade,
  watchTrades,
  type Loaded,
} from "@/lib/trade-client";
import { currentDraft, emptyDraft, findAnalysis } from "@/lib/trade-draft";
import { TradeView, type TradeState } from "./trade-view";

const INITIAL: TradeState = {
  phase: "loading",
  message: null,
  rejected: false,
  setup: null,
  analyses: [],
  draft: null,
  selectedId: null,
  submitting: false,
};

function withLoaded(
  state: TradeState,
  setup: Loaded<TradeSetup>,
  trades: Loaded<Trades>,
): TradeState {
  const failed = [setup, trades].find((loaded) => loaded.status !== "ok");
  if (failed?.status === "login")
    return { ...INITIAL, phase: "login", draft: state.draft };
  if (setup.status !== "ok" || trades.status !== "ok")
    return {
      ...state,
      phase: "unavailable",
      message: failed?.status === "error" ? failed.message : null,
    };
  const { analyses } = trades.data;
  return {
    ...INITIAL,
    phase: "ready",
    setup: setup.data,
    analyses,
    draft: state.draft
      ? currentDraft(state.draft, setup.data)
      : emptyDraft(setup.data),
    selectedId: analyses.find(isUnfinished)?.id ?? null,
  };
}

function withTrades(state: TradeState, trades: Loaded<Trades>): TradeState {
  if (trades.status === "ok")
    return { ...state, analyses: trades.data.analyses };
  if (trades.status === "login")
    return { ...INITIAL, phase: "login", draft: state.draft };
  return state;
}

export function TradeApp() {
  const [state, setState] = useState<TradeState>(INITIAL);
  // An answer already on its way when a trade is submitted would hide the new one.
  const waiting =
    state.phase === "ready" &&
    !state.submitting &&
    state.analyses.some(isUnfinished);

  const load = useCallback(async () => {
    const [setup, trades] = await Promise.all([fetchSetup(), fetchTrades()]);
    setState((current) => withLoaded(current, setup, trades));
  }, []);

  useEffect(() => {
    let left = false;
    void Promise.all([fetchSetup(), fetchTrades()]).then(([setup, trades]) => {
      if (!left) setState((current) => withLoaded(current, setup, trades));
    });
    return () => {
      left = true;
    };
  }, []);

  useEffect(() => {
    if (!waiting) return;
    return watchTrades(
      fetchTrades,
      (trades) => setState((current) => withTrades(current, trades)),
      document,
    );
  }, [waiting]);

  function reload() {
    setState((current) => ({ ...current, phase: "loading" }));
    void load();
  }

  async function onSignIn(password: string) {
    const result = await signIn(password);
    if (result.status === "ok") return reload();
    setState((current) => ({
      ...current,
      rejected: result.status === "rejected",
      message: result.status === "error" ? result.message : null,
    }));
  }

  async function onAnalyze(draft: Offer) {
    setState((current) => ({
      ...current,
      draft,
      message: null,
      submitting: true,
    }));
    const trades = await submitTrade(draft);
    setState((current) => {
      const next = { ...withTrades(current, trades), submitting: false };
      if (trades.status === "error")
        return { ...next, message: trades.message };
      if (trades.status !== "ok") return next;
      const match = findAnalysis(trades.data.analyses, draft);
      return {
        ...next,
        selectedId: match?.id ?? null,
        message: match
          ? null
          : "This offer is outside recent offers. Try again in a few minutes.",
      };
    });
    showResult();
  }

  function onSelect(analysis: Analysis) {
    setState((current) => ({
      ...current,
      selectedId: analysis.id,
      message: null,
      draft: current.setup
        ? currentDraft(analysis.request, current.setup)
        : current.draft,
    }));
    showResult();
  }

  const onReport = useCallback((report: SavedReport | "login") => {
    setState((current) => {
      if (report === "login") return withTrades(current, { status: "login" });
      if (!current.setup || current.phase !== "ready") return current;
      return { ...current, setup: { ...current.setup, league_report: report } };
    });
  }, []);

  return (
    <TradeView
      state={state}
      onReport={onReport}
      onSignIn={(password) => void onSignIn(password)}
      onReload={reload}
      onDraft={(draft) =>
        setState((current) => ({ ...current, draft, message: null }))
      }
      onSelect={onSelect}
      onAnalyze={(draft) => void onAnalyze(draft)}
    />
  );
}

/** On a phone the result renders below both rosters, out of view. */
function showResult() {
  requestAnimationFrame(() =>
    document
      .getElementById("analysis")
      ?.scrollIntoView({ block: "nearest", behavior: "smooth" }),
  );
}
