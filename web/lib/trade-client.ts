/** Browser requests for trade analyses stay on the app origin. */
import { parseUntouchables } from "./cue";
import { finderForm, type FinderDraft } from "./finder-draft";
import type { Offer } from "./multi-offer";
import { parseLeagueTrades, type LeagueTrades } from "./league-trades";
import { parseGameLog, type GameLog } from "./game-log";
import { request } from "./control-client";
import { load, read, type Loaded } from "./loaded";
import { fetchRun, type OpenedRun } from "./opened-run";
import { parseSaved, type PendingTrades } from "./pending";
import type { EntryDraft } from "./pending-entry";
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

export function fetchSetup(): Promise<Loaded<TradeSetup>> {
  return read("/manage/api/trade-setup", "trade_setup", parseTradeSetup);
}

/** Only the commissioner's choice of a person changes the answer. */
export function fetchTrades(member = ""): Promise<Loaded<Trades>> {
  const query = member && `?${new URLSearchParams({ member })}`;
  return read(`/manage/api/trades${query}`, "trades", parseTrades);
}

export function fetchGameLog(player: string): Promise<Loaded<GameLog>> {
  const query = new URLSearchParams({ player });
  return read(`/manage/api/game-log?${query}`, "game_log", parseGameLog);
}

/** Only the opening request queues work. Polls read the existing report. */
export function leagueTrades(start: boolean): Promise<Loaded<LeagueTrades>> {
  return load(
    () =>
      start
        ? request(
            "/manage/api/trade",
            new URLSearchParams({ mode: "league_values" }),
          )
        : request("/manage/api/league-trades"),
    "league_trades",
    parseLeagueTrades,
  );
}

export function submitTrade(
  draft: Offer,
  pending: boolean,
): Promise<Loaded<Trades>> {
  const form = new URLSearchParams({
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
    pending: String(pending),
  });
  return load(() => request("/manage/api/trade", form), "trades", parseTrades);
}

/** Returns everyone on the person's team who is untouchable after the save. */
export function saveUntouchable(
  player: string,
  untouchable: boolean,
): Promise<Loaded<string[]>> {
  const form = new URLSearchParams({
    player,
    untouchable: String(untouchable),
  });
  return load(
    () => request("/manage/api/untouchables", form),
    "untouchables",
    parseUntouchables,
  );
}

export function savePendingTrade({
  id,
  week,
  sides,
}: EntryDraft): Promise<Loaded<PendingTrades>> {
  return changePending({
    action: "save",
    ...(id === undefined ? {} : { id }),
    process_week: String(week),
    sides: JSON.stringify(sides),
  });
}

export function deletePendingTrade(id: string): Promise<Loaded<PendingTrades>> {
  return changePending({ action: "delete", id });
}

function changePending(
  fields: Record<string, string>,
): Promise<Loaded<PendingTrades>> {
  return load(
    () => request("/manage/api/pending-trades", new URLSearchParams(fields)),
    "pending_trades",
    parseSaved,
  );
}

/** Only searches can be refused to someone who may still use the rest of the page. */
async function askFinder(
  answer: () => Promise<unknown>,
): Promise<Loaded<FinderJob>> {
  const loaded = await load(answer, "trade_finder", parseFinder);
  return loaded.status === "error" && loaded.refused
    ? { ...loaded, message: "Trade Finder is off for your account." }
    : loaded;
}

/** The answer carries the id to poll, and the result when an equal search just finished. */
export function startFinder(draft: FinderDraft): Promise<Loaded<FinderJob>> {
  return askFinder(() => request("/manage/api/trade", finderForm(draft)));
}

export function fetchFinder(id: string): Promise<Loaded<FinderJob>> {
  const query = new URLSearchParams({ id });
  return askFinder(() => request(`/manage/api/trade-finder?${query}`));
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

/** Follow one saved offer that the list does not hold. */
export function watchRun(
  id: string,
  onUpdate: (loaded: Loaded<OpenedRun>) => void,
  page: VisiblePage,
): () => void {
  return watch(
    () => fetchRun(id),
    (loaded) =>
      loaded.status === "ok" &&
      !(loaded.data.tool === "offer" && isUnfinished(loaded.data.analysis)),
    onUpdate,
    page,
  );
}

/** Follow one search by its id. */
export function watchFinder(
  id: string,
  onUpdate: (loaded: Loaded<FinderJob>) => void,
  page: VisiblePage,
): () => void {
  return watch(
    () => fetchFinder(id),
    (loaded) => loaded.status === "ok" && !isUnfinished(loaded.data),
    onUpdate,
    page,
  );
}

/** A failed read asks again, unless this person can no longer read it. */
function watch<T>(
  load: () => Promise<Loaded<T>>,
  finished: (loaded: Loaded<T>) => boolean,
  onUpdate: (loaded: Loaded<T>) => void,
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
    const barred =
      loaded.status === "error" && (loaded.ended || loaded.refused);
    if (barred || finished(loaded)) stop();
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
