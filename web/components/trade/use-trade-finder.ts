"use client";

/** Runs one search at a time and keeps it while the visitor looks at other tabs. */
import { useCallback, useEffect, useRef, useState } from "react";
import type { FinderDraft } from "@/lib/finder-draft";
import type { Choice, FitFilter } from "@/lib/finder-groups";
import {
  EMPTY_SESSION,
  openedSession,
  withDraft,
  withMarks,
  withPoll,
  withSearch,
  withStarted,
  type FinderSession,
} from "@/lib/finder-session";
import { isUnfinished } from "@/lib/trade";
import { startFinder, watchFinder } from "@/lib/trade-client";
import type { FinderJob } from "@/lib/trade-finder";

export interface FinderControls {
  session: FinderSession;
  onDraft: (draft: FinderDraft) => void;
  onFind: (draft: FinderDraft) => void;
  /** Show a saved search without starting one. */
  onOpen: (job: FinderJob, draft: FinderDraft) => void;
  onFilter: (filter: FitFilter) => void;
  onChoose: (choice: Choice) => void;
  onUntouchables: (players: string[]) => void;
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

  async function onFind(draft: FinderDraft) {
    if (starting.current) return;
    starting.current = true;
    const request = ++latest.current;
    setSession((current) => withSearch(current, draft));
    const loaded = await startFinder(draft);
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

  const onOpen = useCallback(
    (job: FinderJob, draft: FinderDraft) =>
      setSession(openedSession(job, draft)),
    [],
  );

  return {
    session,
    onDraft,
    onOpen,
    onFind: (draft) => void onFind(draft),
    onFilter: (filter) => setSession((current) => ({ ...current, filter })),
    onChoose: (choice) => setSession((current) => ({ ...current, choice })),
    onUntouchables: (players) =>
      setSession((current) => withMarks(current, players)),
  };
}
