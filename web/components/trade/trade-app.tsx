"use client";

/** Owns the offer being built and follows its analysis until it finishes. */
import { useCallback, useEffect, useState } from "react";
import { withUntouchables } from "@/lib/cue";
import { savedPending, savePending, usesPending } from "@/lib/pending";
import type { Loaded } from "@/lib/loaded";
import type { Offer } from "@/lib/multi-offer";
import { fetchRun, type OpenedRun } from "@/lib/opened-run";
import type { SavedReport } from "@/lib/league-trades";
import { isUnfinished, type Analysis } from "@/lib/trade";
import {
  fetchSetup,
  fetchTrades,
  submitTrade,
  watchRun,
  watchTrades,
} from "@/lib/trade-client";
import {
  LOADING,
  unlisted,
  withChosen,
  withDraft,
  withEdited,
  withLoaded,
  withMember,
  withOpened,
  withPending,
  withPendingSaved,
  withSubmitted,
  withTrades,
  withUsed,
} from "@/lib/trade-session";
import { TradeView } from "./trade-view";
import { useTradeFinder } from "./use-trade-finder";

export function TradeApp({ tab, run }: { tab?: string; run?: string }) {
  const [state, setState] = useState(() => ({
    ...LOADING,
    pending: savedPending(),
  }));
  const [view, setView] = useState(tab);
  const [opened, setOpened] = useState<Loaded<OpenedRun> | null>(null);
  /** Replaced to load everything again. */
  const [request, setRequest] = useState({ run });
  const finder = useTradeFinder();
  const { onOpen } = finder;
  // An answer already on its way when a trade is submitted would hide the new one.
  const waiting =
    state.phase === "ready" &&
    !state.submitting &&
    state.analyses.some(isUnfinished);

  useEffect(() => {
    let left = false;
    void Promise.all([
      fetchSetup(),
      fetchTrades(),
      request.run === undefined ? null : fetchRun(request.run),
    ]).then(([setup, trades, saved]) => {
      if (left) return;
      setState((current) => withLoaded(current, setup, trades));
      setOpened(saved);
      if (saved?.status !== "ok") return;
      const { data } = saved;
      if (data.tool === "offer")
        setState((current) => withOpened(current, data.analysis));
      else {
        const { start_week, pending } = data.draft;
        setState((current) => withUsed(current, start_week, pending));
        onOpen(data.job, data.draft);
      }
      setView(data.tool === "offer" ? "offer" : "finder");
    });
    return () => {
      left = true;
    };
  }, [request, onOpen]);

  const { member } = state;
  useEffect(() => {
    if (!waiting) return;
    return watchTrades(
      () => fetchTrades(member),
      (trades) => setState((current) => withTrades(current, trades, member)),
      document,
    );
  }, [waiting, member]);

  const following = unlisted(state);
  useEffect(() => {
    if (following === null) return;
    return watchRun(
      following,
      (loaded) => {
        if (loaded.status === "error")
          setState((current) => withTrades(current, loaded));
        else if (loaded.data.tool === "offer") {
          const { analysis } = loaded.data;
          setState((current) => ({ ...current, opened: analysis }));
        }
      },
      document,
    );
  }, [following]);

  /** From here on the page shows this person's own work. */
  function leaveRun() {
    if (opened === null) return;
    setOpened(null);
    window.history.replaceState(null, "", "/trade");
  }

  function reload() {
    setState((current) => ({ ...current, phase: "loading" }));
    setRequest({ run: opened ? run : undefined });
  }

  async function onMember(chosen: string) {
    setState((current) => withMember(current, chosen));
    const trades = await fetchTrades(chosen);
    setState((current) => withChosen(current, chosen, member, trades));
  }

  async function onAnalyze(draft: Offer, used = state.pending) {
    leaveRun();
    const { setup, pending } = withUsed(state, draft.start_week, used);
    setState((current) => ({
      ...current,
      draft,
      pending,
      message: null,
      submitting: true,
    }));
    const trades = await submitTrade(
      draft,
      setup !== null && usesPending(setup, pending),
    );
    setState((current) => withSubmitted(current, draft, trades));
    show("analysis");
  }

  function onSelect(analysis: Analysis) {
    leaveRun();
    setState((current) => withOpened(current, analysis));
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
      tab={view}
      run={opened}
      onTab={setView}
      onReport={onReport}
      onReload={reload}
      onDraft={(draft) => setState((current) => withDraft(current, draft))}
      onMember={(chosen) => void onMember(chosen)}
      onSelect={onSelect}
      onAnalyze={(draft, used) => void onAnalyze(draft, used)}
      onEdit={(draft, used) =>
        setState((current) => withEdited(current, draft, used))
      }
      onPending={(on) => {
        savePending(on);
        setState((current) => withPending(current, on));
      }}
      onPendingSaved={(pending) =>
        setState((current) => withPendingSaved(current, pending))
      }
      onUntouchables={(players) => {
        setState((current) =>
          current.setup
            ? { ...current, setup: withUntouchables(current.setup, players) }
            : current,
        );
        finder.onUntouchables(players);
      }}
      finder={{
        ...finder,
        onFind: (draft) => {
          leaveRun();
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
