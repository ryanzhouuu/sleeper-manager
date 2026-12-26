"use client";

/** Runs one search at a time and keeps it while the visitor looks at other tabs. */
import { useEffect, useRef, useState } from "react";
import { emptyFinder, type FinderDraft } from "@/lib/finder-draft";
import type { Choice, FitFilter } from "@/lib/finder-groups";
import {
  EMPTY_SESSION,
  withDraft,
  withPoll,
  withSearch,
  withStarted,
  type FinderSession,
} from "@/lib/finder-session";
import { isUnfinished, type TradeSetup } from "@/lib/trade";
import { startFinder, watchFinder } from "@/lib/trade-client";

export interface FinderControls {
  session: FinderSession;
  onDraft: (draft: FinderDraft) => void;
  onFind: (draft: FinderDraft, password?: string) => void;
  onFilter: (filter: FitFilter) => void;
  onChoose: (choice: Choice) => void;
  /** An untouched form follows the visitor's newly picked team. */
  onTeam: (setup: TradeSetup) => void;
}

export function useTradeFinder(): FinderControls {
  const [session, setSession] = useState(EMPTY_SESSION);
  const latest = useRef(0);
  const starting = useRef(false);
  const { job } = session;
  const following = job && isUnfinished(job) ? job.id : null;

  useEffect(() => {
    if (following === null) return;
    return watchFinder(
      following,
      (loaded) => setSession((current) => withPoll(current, following, loaded)),
      document,
    );
  }, [following]);

  async function onFind(draft: FinderDraft, password?: string) {
    if (starting.current) return;
    starting.current = true;
    const request = ++latest.current;
    setSession((current) => withSearch(current, draft));
    const loaded = await startFinder(draft, password);
    if (request !== latest.current) return;
    starting.current = false;
    setSession((current) => withStarted(current, loaded));
  }

  function onDraft(draft: FinderDraft) {
    const next = withDraft(session, draft);
    if (session.starting !== null && next.starting === null) {
      latest.current += 1;
      starting.current = false;
    }
    setSession((current) => withDraft(current, draft));
  }

  return {
    session,
    onDraft,
    onFind: (draft, password) => void onFind(draft, password),
    onFilter: (filter) => setSession((current) => ({ ...current, filter })),
    onChoose: (choice) => setSession((current) => ({ ...current, choice })),
    onTeam: (setup) =>
      setSession((current) => {
        const { draft } = current;
        const untouched = !draft || draft.give.length + draft.get.length === 0;
        return untouched
          ? { ...current, draft: emptyFinder(setup, draft ?? undefined) }
          : current;
      }),
  };
}
