/** Server pages and fixed route handlers are the only callers of the private Worker. */
import { parseAnalytics, parseRuns } from "./analytics";
import { parseControlDocument } from "./control-document";
import type { ControlDocument } from "./control-types";
import { parseUntouchables } from "./cue";
import { parseGameLog } from "./game-log";
import { parseLeagueTrades } from "./league-trades";
import { parseRun } from "./opened-run";
import { parseMembers, parseTeams } from "./members";
import { parseSaved } from "./pending";
import { parseTrades, parseTradeSetup } from "./trade";
import { parseFinder } from "./trade-finder";
import { parseViewer } from "./viewer";
import { pickCookie } from "./worker-cookies";

type WorkerPath =
  | "/manage"
  | "/manage/replan"
  | "/manage/logout"
  | "/manage/override"
  | "/manage/trade"
  | "/manage/league-trades"
  | "/manage/game-log"
  | "/manage/trade-finder"
  | "/manage/trades"
  | "/manage/trade-setup"
  | "/manage/teams"
  | "/manage/claim"
  | "/manage/members"
  | "/manage/analytics"
  | "/manage/runs"
  | "/manage/run"
  | "/manage/untouchables"
  | "/manage/pending-trades";
const READABLE: ReadonlySet<WorkerPath> = new Set<WorkerPath>([
  "/manage",
  "/manage/league-trades",
  "/manage/game-log",
  "/manage/trade-finder",
  "/manage/trades",
  "/manage/trade-setup",
  "/manage/teams",
  "/manage/members",
  "/manage/analytics",
  "/manage/runs",
  "/manage/run",
]);
const RESPONSE_HEADERS = {
  "cache-control": "no-store",
  "referrer-policy": "same-origin",
};
export const UNAVAILABLE: ControlDocument = {
  status: "message",
  title: "Controls unavailable",
  message: "Could not reach your league. Try again shortly.",
};

/** Derive a fixed origin from HOME_URL without forwarding arbitrary browser destinations. */
export function backendUrl(
  path: WorkerPath | "/manage/league" | "/auth/start" | "/auth/callback",
  query = "",
): URL {
  const home = new URL(process.env.HOME_URL ?? "");
  if (
    !["http:", "https:"].includes(home.protocol) ||
    home.username ||
    home.password
  )
    throw new Error("Invalid backend");
  const url = new URL(path, home.origin);
  url.search = query;
  return url;
}

/** Keep upstream redirects manual so a session cookie cannot follow another host. */
export async function fetchControl(
  path: WorkerPath,
  options: { cookie?: string; query?: string; body?: string } = {},
): Promise<Response> {
  const url = backendUrl(path, options.query);
  const headers = new Headers({ accept: "application/json" });
  const cookie = pickCookie(options.cookie ?? "", "legends_session");
  if (cookie) headers.set("cookie", cookie);
  if (options.body !== undefined) {
    headers.set("content-type", "application/x-www-form-urlencoded");
    headers.set("origin", url.origin);
  }
  return fetch(url, {
    method: options.body === undefined ? "GET" : "POST",
    headers,
    body: options.body,
    cache: "no-store",
    redirect: "manual",
    signal: AbortSignal.timeout(20_000),
  });
}

/** Bound the actual stream as well as Content-Length before forwarding forms. */
async function formBody(request: Request): Promise<string> {
  if (
    request.headers.get("content-type")?.split(";")[0] !==
    "application/x-www-form-urlencoded"
  )
    throw new Error("Invalid form");
  const reader = request.body?.getReader();
  if (!reader) throw new Error("Invalid form");
  const decoder = new TextDecoder("utf-8", { fatal: true });
  let size = 0;
  let body = "";
  try {
    while (true) {
      const part = await reader.read();
      if (part.done) return body + decoder.decode();
      size += part.value.byteLength;
      if (size > 16_384) {
        await reader.cancel();
        throw new Error("Form too large");
      }
      body += decoder.decode(part.value, { stream: true });
    }
  } finally {
    reader.releaseLock();
  }
}

/** Validate the Vercel browser origin before translating it to the Worker's origin. */
function sameOrigin(request: Request): boolean {
  try {
    const origin = new URL(request.headers.get("origin") ?? "");
    const url = new URL(request.url);
    const host =
      request.headers.get("x-forwarded-host")?.split(",")[0].trim() ??
      request.headers.get("host") ??
      url.host;
    const protocol =
      request.headers.get("x-forwarded-proto")?.split(",")[0].trim() ??
      url.protocol.slice(0, -1);
    return (
      ["http:", "https:"].includes(origin.protocol) &&
      origin.origin === request.headers.get("origin") &&
      origin.host === host &&
      origin.protocol === `${protocol}:`
    );
  } catch {
    return false;
  }
}

/** Only documents this app understands reach the browser. */
function parseDocument(value: unknown) {
  switch ((value as { status?: unknown } | null)?.status) {
    case "league_trades":
      return parseLeagueTrades(value);
    case "game_log":
      return parseGameLog(value);
    case "trade_finder":
      return parseFinder(value);
    case "trades":
      return parseTrades(value);
    case "trade_setup":
      return parseTradeSetup(value);
    case "teams":
      return { status: "teams", teams: parseTeams(value) };
    case "members":
      return { status: "members", ...parseMembers(value) };
    case "analytics":
      return { status: "analytics", ...parseAnalytics(value) };
    case "runs":
      return { status: "runs", ...parseRuns(value) };
    case "run":
      return parseRun(value);
    case "untouchables":
      return { status: "untouchables", players: parseUntouchables(value) };
    case "pending_trades":
      return { status: "pending_trades", pending: parseSaved(value) };
    case "viewer":
      return { status: "viewer", ...parseViewer(value) };
    default:
      return parseControlDocument(value);
  }
}

export async function forwardControl(
  request: Request,
  path: WorkerPath,
  query?: string,
): Promise<Response> {
  const post = request.method === "POST";
  if (!post && (request.method !== "GET" || !READABLE.has(path)))
    return Response.json(
      { status: "message", title: "Method not allowed" },
      { status: 405, headers: RESPONSE_HEADERS },
    );
  if (post && !sameOrigin(request))
    return Response.json(
      { status: "message", title: "Request rejected" },
      { status: 403, headers: RESPONSE_HEADERS },
    );
  let body: string | undefined;
  try {
    if (post) body = await formBody(request);
  } catch {
    return Response.json(
      { status: "message", title: "Invalid form" },
      { status: 400, headers: RESPONSE_HEADERS },
    );
  }
  try {
    const upstream = await fetchControl(path, {
      cookie: request.headers.get("cookie") ?? "",
      query,
      body,
    });
    const headers = new Headers(RESPONSE_HEADERS);
    const cookie = upstream.headers.get("set-cookie");
    if (cookie?.startsWith("legends_session="))
      headers.set("set-cookie", cookie);
    if (upstream.status === 303 && upstream.headers.get("location") === "/")
      return Response.json({ status: "saved" }, { headers });
    const data = parseDocument(await upstream.json());
    return Response.json(data, { status: upstream.status, headers });
  } catch {
    return Response.json(UNAVAILABLE, {
      status: 502,
      headers: RESPONSE_HEADERS,
    });
  }
}
