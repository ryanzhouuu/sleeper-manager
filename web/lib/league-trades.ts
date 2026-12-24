/** Validate both ends of each exchange before comparing the players. */
export interface Side {
  roster_id: number;
  give: string[];
  get: string[];
}

export interface Deal {
  id: string;
  week: number;
  names: Record<string, string>;
  sides: Side[];
  other_assets: boolean;
}

export interface PlayerPrices {
  weekly_points: Record<string, number | null>;
  replacement: { name: string; weekly_points: number } | null;
  /** Only offers saved before scaled pricing can omit this field. */
  trade_values?: Record<string, number | null>;
}

export interface Report extends PlayerPrices {
  schema: 1;
  data_from: string;
  start_week: number;
  trades: Deal[];
  trade_values: Record<string, number | null>;
}

export interface SavedReport {
  status: "league_trades";
  state: "done";
  saved_at: string;
  fresh_until: string;
  result: Report;
}

export type LeagueTrades =
  | SavedReport
  | {
      status: "league_trades";
      state: "queued" | "running" | "failed" | "done" | "empty";
      result: { schema: 1; error: { text: string } } | null;
    };

function timestamp(value: unknown) {
  const time = text(value);
  if (!Number.isFinite(Date.parse(time))) throw new Error("Invalid timestamp");
  return time;
}

/** A bad cached report shouldn't prevent anyone from building an offer. */
export function savedReport(value: unknown): SavedReport | undefined {
  if (value == null) return;
  try {
    const report = parseLeagueTrades(value);
    if ("saved_at" in report) return report;
  } catch {
    return;
  }
}

function row(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value))
    throw new Error("Invalid report");
  return value as Record<string, unknown>;
}

function text(value: unknown): string {
  if (typeof value !== "string" || !value) throw new Error("Missing text");
  return value;
}

function points(value: unknown): number {
  if (typeof value !== "number" || !Number.isFinite(value))
    throw new Error("Invalid score");
  return value;
}

/** Reject partial price maps so a package never mixes two scales. */
export function tradeValues(value: unknown, ids: Iterable<string>) {
  const data = row(value);
  return Object.fromEntries(
    Array.from(ids, (id) => [id, data[id] === null ? null : points(data[id])]),
  );
}

function integer(value: unknown, minimum: number): number {
  const n = points(value);
  if (!Number.isSafeInteger(n) || n < minimum)
    throw new Error("Invalid number");
  return n;
}

function list<T>(value: unknown, read: (v: unknown) => T): T[] {
  if (!Array.isArray(value)) throw new Error("Invalid list");
  return value.map(read);
}

function deal(value: unknown): Deal {
  const d = row(value);
  const sides = list(d.sides, (entry) => {
    const side = row(entry);
    return {
      roster_id: integer(side.roster_id, 1),
      give: list(side.give, text),
      get: list(side.get, text),
    };
  });
  const sent = sides.flatMap((s) => s.give);
  const received = new Set(sides.flatMap((s) => s.get));
  if (
    sides.length < 2 ||
    new Set(sides.map((s) => s.roster_id)).size !== sides.length ||
    new Set(sent).size !== sent.length ||
    received.size !== sent.length ||
    sides.flatMap((s) => s.get).length !== sent.length ||
    sent.some((id) => !received.has(id)) ||
    sides.some((s) => s.give.some((id) => s.get.includes(id))) ||
    typeof d.other_assets !== "boolean"
  )
    throw new Error("Invalid exchange");
  const names = Object.fromEntries(
    sent.map((id) => [id, text(row(d.names)[id])]),
  );
  return {
    id: text(d.id),
    week: integer(d.week, 0),
    names,
    sides,
    other_assets: d.other_assets,
  };
}

/** Strip unrelated fields before the proxy relays a report. */
export function parseLeagueTrades(value: unknown): LeagueTrades {
  const { status, state, result, saved_at, fresh_until } = row(value);
  if (status !== "league_trades") throw new Error("Invalid status");
  if (
    state === "empty" ||
    state === "failed" ||
    state === "queued" ||
    state === "running"
  )
    return { status, state, result: null };
  if (state !== "done") throw new Error("Invalid report state");
  const data = row(result);
  if (data.schema !== 1) throw new Error("Invalid schema");
  if (data.error)
    return {
      status,
      state,
      result: { schema: 1, error: { text: text(row(data.error).text) } },
    };
  const trades = list(data.trades, deal);
  const scores = row(data.weekly_points);
  const ids = new Set([
    ...Object.keys(scores),
    ...trades.flatMap((d) => Object.keys(d.names)),
  ]);
  const weekly_points = Object.fromEntries(
    [...ids].map((id) => [id, scores[id] === null ? null : points(scores[id])]),
  );
  const best = data.replacement === null ? null : row(data.replacement);
  return {
    status,
    state,
    saved_at: timestamp(saved_at),
    fresh_until: timestamp(fresh_until),
    result: {
      schema: 1,
      data_from: text(data.data_from),
      start_week: integer(data.start_week, 1),
      trades,
      replacement: best && {
        name: text(best.name),
        weekly_points: points(best.weekly_points),
      },
      weekly_points,
      trade_values: tradeValues(data.trade_values, ids),
    },
  };
}

/** A missing estimate makes the whole package unknown. Compare displayed tenths. */
export function packageValue(
  ids: string[],
  report: PlayerPrices,
): number | null {
  let tenths = 0;
  for (const id of ids) {
    if (report.replacement && report.trade_values) {
      const value = report.trade_values[id];
      if (value == null) return null;
      tenths += Math.round(value * 10);
    } else {
      const score = report.weekly_points[id];
      if (score == null) return null;
      tenths +=
        Math.round(score * 10) -
        Math.round((report.replacement?.weekly_points ?? 0) * 10);
    }
  }
  return tenths / 10;
}

/** Net value received, or the total received when no free agent sets a benchmark. */
export function sideValue(side: Side, report: Report): number | null {
  const received = packageValue(side.get, report);
  if (!report.replacement) return received;
  const sent = packageValue(side.give, report);
  return received === null || sent === null
    ? null
    : Math.round((received - sent) * 10) / 10;
}

export interface TeamRecord {
  roster_id: number;
  trades: number;
  net: number;
  /** Trades left out of the total because a player has no projection. */
  unpriced: number;
}

/** Every team's season of trades at today's prices, best first. */
export function teamRanking(report: Report, teams: number[]): TeamRecord[] {
  return teams
    .map((roster_id) => {
      const values = report.trades
        .flatMap((deal) => deal.sides)
        .filter((side) => side.roster_id === roster_id)
        .map((side) => sideValue(side, report));
      const total = values.reduce<number>(
        (sum, value) => sum + (value ?? 0),
        0,
      );
      return {
        roster_id,
        trades: values.length,
        net: Math.round(total * 10) / 10,
        unpriced: values.filter((value) => value === null).length,
      };
    })
    .sort((a, b) => b.net - a.net);
}
