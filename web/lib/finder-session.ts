/** One browser's search: what is being set up, what was searched, and where it is read. */
import { searchTeams, type FinderDraft } from "./finder-draft";
import type { Choice, FitFilter } from "./finder-groups";
import { isUnfinished } from "./trade";
import type { Loaded } from "./loaded";
import type { FinderJob } from "./trade-finder";

export interface FinderSession {
  /** Null until the first edit, so the form starts from the loaded rosters. */
  draft: FinderDraft | null;
  /** The search on its way to the Worker, before it has an id. */
  starting: FinderDraft | null;
  /** The search that ``job`` answers, which the form may have moved on from. */
  searched: FinderDraft | null;
  job: FinderJob | null;
  message: string | null;
  filter: FitFilter;
  choice: Choice | null;
}

export const EMPTY_SESSION: FinderSession = {
  draft: null,
  starting: null,
  searched: null,
  job: null,
  message: null,
  filter: "all",
  choice: null,
};

/** Someone's saved search, shown as if it had been started here. */
export function openedSession(
  job: FinderJob,
  draft: FinderDraft,
): FinderSession {
  return { ...EMPTY_SESSION, job, draft, searched: draft };
}

export function isSearching({ starting, job }: FinderSession): boolean {
  return starting !== null || (job !== null && isUnfinished(job));
}

/** Another team makes a pending answer useless; finished offers stay until replaced. */
export function withDraft(
  session: FinderSession,
  draft: FinderDraft,
): FinderSession {
  const { starting, job, searched } = session;
  const waiting = job !== null && isUnfinished(job);
  const abandoned = (search: FinderDraft | null) =>
    search !== null && searchTeams(search) !== searchTeams(draft);
  return {
    ...session,
    draft,
    message: null,
    ...(abandoned(starting) ? { starting: null } : {}),
    ...(waiting && abandoned(searched) ? { job: null, searched: null } : {}),
  };
}

export function withSearch(
  session: FinderSession,
  draft: FinderDraft,
): FinderSession {
  return { ...session, draft, starting: draft, message: null };
}

export function withStarted(
  session: FinderSession,
  loaded: Loaded<FinderJob>,
): FinderSession {
  const { starting } = session;
  return loaded.status === "ok"
    ? {
        ...session,
        starting: null,
        searched: starting,
        job: loaded.data,
        filter: "all",
        choice: null,
      }
    : { ...session, starting: null, message: loaded.message };
}

export function withPoll(
  session: FinderSession,
  id: string,
  loaded: Loaded<FinderJob>,
): FinderSession {
  if (session.job?.id !== id) return session;
  if (loaded.status === "ok")
    return { ...session, job: loaded.data, message: null };
  return {
    ...session,
    message: loaded.message,
    ...(loaded.ended || loaded.refused ? { job: null, searched: null } : {}),
  };
}
