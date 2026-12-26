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
  submitTrade,
  watchTrades,
  type Loaded,
} from "@/lib/trade-client";
import {
  currentDraft,
  draftForTeam,
  emptyDraft,
  findAnalysis,
} from "@/lib/trade-draft";
import { saveTeam, withSavedTeam } from "@/lib/your-team";
import { TradeView, type TradeState } from "./trade-view";
import { useTradeFinder } from "./use-trade-finder";

const INITIAL: TradeState = {
  phase: "loading",
  message: null,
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
  if (setup.status !== "ok" || trades.status !== "ok")
    return {
      ...state,
      phase: "unavailable",
      message: failed?.status === "error" ? failed.message : null,
    };
  const { analyses } = trades.data;
  const league = withSavedTeam(setup.data);
  return {
    ...INITIAL,
    phase: "ready",
    setup: league,
    analyses,
    draft: state.draft ? currentDraft(state.draft, league) : emptyDraft(league),
    selectedId: analyses.find(isUnfinished)?.id ?? null,
  };
}

function withTrades(state: TradeState, trades: Loaded<Trades>): TradeState {
  if (trades.status === "ok")
    return { ...state, analyses: trades.data.analyses };
  return state;
}

export function TradeApp() {
  const [state, setState] = useState<TradeState>(INITIAL);
  const finder = useTradeFinder();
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
      const match = findAnalysis(trades.data.analyses, draft);
      return {
        ...next,
        selectedId: match?.id ?? null,
        message: match
          ? null
          : "This offer is outside recent offers. Try again in a few minutes.",
      };
    });
    show("analysis");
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
    show("analysis");
  }

  function onTeam(you: number | undefined) {
    saveTeam(you);
    if (state.setup) finder.onTeam({ ...state.setup, you });
    setState((current) => {
      if (!current.setup || !current.draft) return current;
      const setup = { ...current.setup, you };
      return { ...current, setup, draft: draftForTeam(current.draft, setup) };
    });
  }

  const onReport = useCallback((report: SavedReport) => {
    setState((current) => {
      if (!current.setup || current.phase !== "ready") return current;
      return { ...current, setup: { ...current.setup, league_report: report } };
    });
  }, []);

  return (
    <TradeView
      state={state}
      onReport={onReport}
      onTeam={onTeam}
      onReload={reload}
      onDraft={(draft) =>
        setState((current) => ({ ...current, draft, message: null }))
      }
      onSelect={onSelect}
      onAnalyze={(draft) => void onAnalyze(draft)}
      onEdit={(draft) =>
        setState((current) => ({
          ...current,
          draft,
          message: null,
          selectedId: null,
        }))
      }
      finder={{
        ...finder,
        onFind: (draft, password) => {
          finder.onFind(draft, password);
          show("finder-results");
        },
      }}
    />
  );
}

/** On a phone the result renders below both rosters, out of view. */
function show(id: string) {
  requestAnimationFrame(() =>
    document
      .getElementById(id)
      ?.scrollIntoView({ block: "nearest", behavior: "smooth" }),
  );
}
