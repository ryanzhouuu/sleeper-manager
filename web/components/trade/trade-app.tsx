"use client";

/** Owns the offer being built and follows its analysis until it finishes. */
import { useCallback, useEffect, useState } from "react";
import type { Offer } from "@/lib/multi-offer";
import type { SavedReport } from "@/lib/league-trades";
import { isUnfinished, type Analysis } from "@/lib/trade";
import {
  fetchSetup,
  fetchTrades,
  submitTrade,
  watchTrades,
} from "@/lib/trade-client";
import { currentDraft } from "@/lib/trade-draft";
import {
  LOADING,
  withChosen,
  withLoaded,
  withMember,
  withSubmitted,
  withTrades,
} from "@/lib/trade-session";
import { TradeView } from "./trade-view";
import { useTradeFinder } from "./use-trade-finder";

export function TradeApp({ tab }: { tab?: string }) {
  const [state, setState] = useState(LOADING);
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

  const { member } = state;
  useEffect(() => {
    if (!waiting) return;
    return watchTrades(
      () => fetchTrades(member),
      (trades) => setState((current) => withTrades(current, trades, member)),
      document,
    );
  }, [waiting, member]);

  function reload() {
    setState((current) => ({ ...current, phase: "loading" }));
    void load();
  }

  async function onMember(chosen: string) {
    setState((current) => withMember(current, chosen));
    const trades = await fetchTrades(chosen);
    setState((current) => withChosen(current, chosen, member, trades));
  }

  async function onAnalyze(draft: Offer) {
    setState((current) => ({
      ...current,
      draft,
      message: null,
      submitting: true,
    }));
    const trades = await submitTrade(draft);
    setState((current) => withSubmitted(current, draft, trades));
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

  const onReport = useCallback((report: SavedReport) => {
    setState((current) => {
      if (!current.setup || current.phase !== "ready") return current;
      return { ...current, setup: { ...current.setup, league_report: report } };
    });
  }, []);

  return (
    <TradeView
      state={state}
      tab={tab}
      onReport={onReport}
      onReload={reload}
      onDraft={(draft) =>
        setState((current) => ({ ...current, draft, message: null }))
      }
      onMember={(chosen) => void onMember(chosen)}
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
        onFind: (draft) => {
          finder.onFind(draft);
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
