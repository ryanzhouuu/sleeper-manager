/** Browser requests for trade analyses stay on the app origin. */
import { finderForm, type FinderDraft } from "./finder-draft";
import type { Offer } from "./multi-offer";
import { parseLeagueTrades, type LeagueTrades } from "./league-trades";
import { parseGameLog, type GameLog } from "./game-log";
import { parseControlDocument } from "./control-document";
import {
  isUnfinished,
  parseTrades,
  parseTradeSetup,
  type Trades,
  type TradeSetup,
} from "./trade";
import { parseFinder, type FinderJob } from "./trade-finder";

/** Most answers arrive within seconds, so check often at first. */
const FAST_POLL_MS = 1000;
const FAST_POLLS = 10;
export const POLL_MS = 3000;

export type Loaded<T> =
  { status: "ok"; data: T } | { status: "error"; message: string };

/** Searches need the owner's session; ``rejected`` means a key was tried. */
export interface Locked {
  status: "locked";
  rejected: boolean;
}
export type FinderAnswer = Loaded<FinderJob> | Locked;

const UNREACHABLE = {
  status: "error",
  message: "Could not reach your league.",
} as const;

async function request(path: string, body?: URLSearchParams): Promise<unknown> {
  const response = await fetch(path, {
    method: body ? "POST" : "GET",
    body,
    cache: "no-store",
    credentials: "same-origin",
    signal: AbortSignal.timeout(25_000),
  });
  return response.json();
}

/** Anything other than the expected document is a message or unusable. */
function interpret<T>(
  value: unknown,
  status: string,
  parse: (value: unknown) => T,
): Loaded<T> {
  if ((value as { status?: unknown } | null)?.status === status)
    return { status: "ok", data: parse(value) };
  const document = parseControlDocument(value);
  if (document.status !== "message") return UNREACHABLE;
  return {
    status: "error",
    message: document.message
      ? `${document.title}. ${document.message}`
      : document.title,
  };
}

export async function fetchSetup(): Promise<Loaded<TradeSetup>> {
  try {
    const value = await request("/manage/api/trade-setup");
    return interpret(value, "trade_setup", parseTradeSetup);
  } catch {
    return UNREACHABLE;
  }
}

export async function fetchTrades(): Promise<Loaded<Trades>> {
  try {
    const value = await request("/manage/api/trades");
    return interpret(value, "trades", parseTrades);
  } catch {
    return UNREACHABLE;
  }
}

export async function fetchGameLog(player: string): Promise<Loaded<GameLog>> {
  try {
    const query = new URLSearchParams({ player });
    const value = await request(`/manage/api/game-log?${query}`);
    return interpret(value, "game_log", parseGameLog);
  } catch {
    return UNREACHABLE;
  }
}

/** Only the opening request queues work. Polls read the existing report. */
export async function leagueTrades(
  start: boolean,
): Promise<Loaded<LeagueTrades>> {
  try {
    const value = start
      ? await request(
          "/manage/api/trade",
          new URLSearchParams({ mode: "league_values" }),
        )
      : await request("/manage/api/league-trades");
    return interpret(value, "league_trades", parseLeagueTrades);
  } catch {
    return UNREACHABLE;
  }
}

export async function submitTrade(draft: Offer): Promise<Loaded<Trades>> {
  try {
    const value = await request(
      "/manage/api/trade",
      new URLSearchParams({
        ...("sides" in draft
          ? { mode: draft.mode, sides: JSON.stringify(draft.sides) }
          : {
              ...(draft.my_roster_id === undefined
                ? {}
                : { my_roster_id: String(draft.my_roster_id) }),
              their_roster_id: String(draft.their_roster_id),
              give: draft.give.join(),
              get: draft.get.join(),
              my_drops: draft.my_drops.join(),
              their_drops: draft.their_drops.join(),
            }),
        returns: Object.entries(draft.returns)
          .map(([player, date]) => `${player}:${date}`)
          .join(),
        start_week: String(draft.start_week),
      }),
    );
    return interpret(value, "trades", parseTrades);
  } catch {
    return UNREACHABLE;
  }
}

function interpretFinder(value: unknown): FinderAnswer {
  return (value as { status?: unknown } | null)?.status === "login"
    ? { status: "locked", rejected: false }
    : interpret(value, "trade_finder", parseFinder);
}

/** The answer carries the id to poll, and the result when an equal search just finished. */
export async function startFinder(
  draft: FinderDraft,
  password?: string,
): Promise<FinderAnswer> {
  try {
    if (password !== undefined) {
      const login = parseControlDocument(
        await request("/manage/api/login", new URLSearchParams({ password })),
      );
      if (login.status === "login") return { status: "locked", rejected: true };
      if (login.status !== "saved")
        return interpret(login, "trade_finder", parseFinder);
    }
    return interpretFinder(
      await request("/manage/api/trade", finderForm(draft)),
    );
  } catch {
    return UNREACHABLE;
  }
}

export async function fetchFinder(id: string): Promise<FinderAnswer> {
  try {
    const query = new URLSearchParams({ id });
    return interpretFinder(await request(`/manage/api/trade-finder?${query}`));
  } catch {
    return UNREACHABLE;
  }
}

type VisiblePage = Pick<
  Document,
  "hidden" | "addEventListener" | "removeEventListener"
>;

/** Refresh until nothing is unfinished, resting while the tab is hidden. */
export function watchTrades(
  load: () => Promise<Loaded<Trades>>,
  onUpdate: (loaded: Loaded<Trades>) => void,
  page: VisiblePage,
): () => void {
  return watch(
    load,
    (loaded) =>
      loaded.status === "ok" && !loaded.data.analyses.some(isUnfinished),
    onUpdate,
    page,
  );
}

/** Follow one search by its id; a failed read asks again until the owner is signed out. */
export function watchFinder(
  id: string,
  onUpdate: (answer: FinderAnswer) => void,
  page: VisiblePage,
): () => void {
  return watch(
    () => fetchFinder(id),
    (answer) =>
      answer.status === "locked" ||
      (answer.status === "ok" && !isUnfinished(answer.data)),
    onUpdate,
    page,
  );
}

function watch<T>(
  load: () => Promise<T>,
  finished: (loaded: T) => boolean,
  onUpdate: (loaded: T) => void,
  page: VisiblePage,
): () => void {
  let timer: ReturnType<typeof setTimeout> | undefined;
  let stopped = false;
  let loading = false;
  let polls = 0;

  async function poll() {
    if (loading) return;
    loading = true;
    polls += 1;
    const loaded = await load();
    loading = false;
    if (stopped) return;
    onUpdate(loaded);
    if (finished(loaded)) stop();
    else schedule();
  }

  function schedule() {
    clearTimeout(timer);
    const wait = polls < FAST_POLLS ? FAST_POLL_MS : POLL_MS;
    if (!page.hidden) timer = setTimeout(() => void poll(), wait);
  }

  function onVisibility() {
    clearTimeout(timer);
    if (!page.hidden) void poll();
  }

  function stop() {
    stopped = true;
    clearTimeout(timer);
    page.removeEventListener("visibilitychange", onVisibility);
  }

  page.addEventListener("visibilitychange", onVisibility);
  schedule();
  return stop;
}
