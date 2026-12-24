/** Browser requests for trade analyses stay on the app origin. */
import type { Offer } from "./multi-offer";
import { parseLeagueTrades, type LeagueTrades } from "./league-trades";
import { parseControlDocument } from "./control-document";
import {
  isUnfinished,
  parseTrades,
  parseTradeSetup,
  type Trades,
  type TradeSetup,
} from "./trade";

/** Most answers arrive within seconds, so check often at first. */
const FAST_POLL_MS = 1000;
const FAST_POLLS = 10;
export const POLL_MS = 3000;

export type Loaded<T> =
  | { status: "ok"; data: T }
  | { status: "login" }
  | { status: "error"; message: string };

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

/** Anything other than the expected document is a sign-in request or a message. */
function interpret<T>(
  value: unknown,
  status: string,
  parse: (value: unknown) => T,
): Loaded<T> {
  if ((value as { status?: unknown } | null)?.status === status)
    return { status: "ok", data: parse(value) };
  const document = parseControlDocument(value);
  if (document.status === "login") return { status: "login" };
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

/** Only the opening request queues work. Polls read the existing report. */
export async function leagueTrades(
  start: boolean,
): Promise<Loaded<LeagueTrades>> {
  try {
    let value: unknown;
    if (start) {
      const session = parseControlDocument(await request("/manage/api"));
      if (session.status === "login") return { status: "login" };
      if (session.status !== "session") return UNREACHABLE;
      if (session.csrf === null) return { status: "login" };
      value = await request(
        "/manage/api/trade",
        new URLSearchParams({ csrf: session.csrf, mode: "league_values" }),
      );
    } else value = await request("/manage/api/league-trades");
    return interpret(value, "league_trades", parseLeagueTrades);
  } catch {
    return UNREACHABLE;
  }
}

export async function submitTrade(draft: Offer): Promise<Loaded<Trades>> {
  try {
    const session = parseControlDocument(await request("/manage/api"));
    if (session.status !== "session") return UNREACHABLE;
    if (session.csrf === null) return { status: "login" };
    const value = await request(
      "/manage/api/trade",
      new URLSearchParams({
        csrf: session.csrf,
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

export async function signIn(
  password: string,
): Promise<
  | { status: "ok" }
  | { status: "rejected" }
  | { status: "error"; message: string }
> {
  try {
    const document = parseControlDocument(
      await request("/manage/api/login", new URLSearchParams({ password })),
    );
    if (document.status === "saved") return { status: "ok" };
    if (document.status === "login") return { status: "rejected" };
    return document.status === "message"
      ? { status: "error", message: document.title }
      : UNREACHABLE;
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
    if (
      loaded.status === "login" ||
      (loaded.status === "ok" && !loaded.data.analyses.some(isUnfinished))
    )
      stop();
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
