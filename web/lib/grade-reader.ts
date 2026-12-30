/** Strict readers for the grades that offers, multi-team trades and searches share. */
import { tradeValues } from "./league-trades";
import type { TeamGrade } from "./multi-offer";
import type {
  NamedPlayer,
  ReturnAssumption,
  RosterMoves,
  TradeResult,
  TradeTeam,
} from "./trade";

export const PERIOD_KEYS = ["next_two", "regular", "playoffs", "all"] as const;
export const ESTIMATE_KEYS = ["blend", "forecast", "season"] as const;
export const VERDICT_CODES = [
  "helps",
  "hurts",
  "depends",
  "close",
  "tradeoff",
] as const;
export const RETURN_SOURCES = ["yours", "espn", "assumed"] as const;

type Change = TradeResult["their_change"];

type Row = Record<string, unknown>;

export function row(value: unknown): Row {
  if (!value || typeof value !== "object" || Array.isArray(value))
    throw new Error("Invalid document");
  return value as Row;
}

export function text(value: unknown): string {
  if (typeof value !== "string") throw new Error("Invalid text");
  return value;
}

export function number(value: unknown): number {
  if (typeof value !== "number" || !Number.isFinite(value))
    throw new Error("Invalid number");
  return value;
}

export function boolean(value: unknown): boolean {
  if (typeof value !== "boolean") throw new Error("Invalid flag");
  return value;
}

export function nullable<T>(
  value: unknown,
  read: (value: unknown) => T,
): T | null {
  return value === null ? null : read(value);
}

export function list<T>(value: unknown, read: (value: unknown) => T): T[] {
  if (!Array.isArray(value)) throw new Error("Invalid list");
  return value.map(read);
}

export function oneOf<T extends string>(
  value: unknown,
  allowed: readonly T[],
): T {
  if (!allowed.includes(value as T)) throw new Error("Unknown value");
  return value as T;
}

export function day(value: unknown): string {
  const date = text(value);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) throw new Error("Invalid date");
  return date;
}

export function schemaOne(value: unknown): 1 {
  if (value !== 1) throw new Error("Unsupported schema");
  return 1;
}

/** Rows keyed by a fixed vocabulary must all be present, in the order they are shown. */
export function complete<K extends string, T extends { key: K }>(
  rows: T[],
  keys: readonly K[],
): T[] {
  if (rows.map(({ key }) => key).join() !== keys.join())
    throw new Error("Incomplete rows");
  return rows;
}

export function named(value: unknown): NamedPlayer {
  const player = row(value);
  return { id: text(player.id), name: text(player.name) };
}

export function change(value: unknown): Change {
  const found = row(value);
  return {
    change: number(found.change),
    low: number(found.low),
    high: number(found.high),
  };
}

export function moves(value: unknown): RosterMoves {
  const found = row(value);
  return {
    dropped: list(found.dropped, named),
    added: list(found.added, named),
    ...(found.reserve === undefined ? {} : { reserve: reserve(found.reserve) }),
  };
}

function reserve(value: unknown): NonNullable<RosterMoves["reserve"]> {
  const found = row(value);
  const count = number(found.count);
  const options = list(found.options, named);
  if (!Number.isSafeInteger(count) || count < 0 || count > options.length)
    throw new Error("Invalid reserve moves");
  return { count, options };
}

export function side(value: unknown): { roster_id: number; name: string } {
  const team = row(value);
  return { roster_id: number(team.roster_id), name: text(team.name) };
}

/** A fantasy team with everyone on its roster. */
export function team(value: unknown): TradeTeam {
  const found = row(value);
  return {
    ...side(found),
    players: list(found.players, (entry) => {
      const player = row(entry);
      return {
        ...named(player),
        positions: list(player.positions, text),
        nba_team: nullable(player.nba_team, text),
        injury_status: nullable(player.injury_status, text),
        reserve: boolean(player.reserve),
        untouchable: boolean(player.untouchable),
        on_block: boolean(player.on_block),
      };
    }),
  };
}

/** Ties count toward the denominator, never as gains or losses. */
export function simulations(value: unknown) {
  if (value === undefined) return undefined;
  const counts = row(value);
  const total = number(counts.total);
  const improved = number(counts.improved);
  const unchanged = number(counts.unchanged);
  if (
    ![total, improved, unchanged].every(Number.isSafeInteger) ||
    total < 1 ||
    improved < 0 ||
    unchanged < 0 ||
    improved + unchanged > total
  )
    throw new Error("Invalid simulation counts");
  return { total, improved, unchanged };
}

/** Older results have no prices. New ones can lack a free agent. */
export function playerValues(value: unknown, players: NamedPlayer[]) {
  if (value === undefined) return undefined;
  const values = row(value);
  const scores = row(values.weekly_points);
  return {
    ...(values.trade_values === undefined
      ? {}
      : {
          trade_values: tradeValues(
            values.trade_values,
            players.map((p) => p.id),
          ),
        }),
    replacement: nullable(values.replacement, (player) => ({
      ...named(player),
      weekly_points: number(row(player).weekly_points),
    })),
    weekly_points: Object.fromEntries(
      players.map(({ id }) => [id, number(scores[id])]),
    ),
  };
}

export function grade(found: Row) {
  const verdict = row(found.verdict);
  return {
    give: list(found.give, named),
    get: list(found.get, named),
    simulations: simulations(found.simulations),
    periods: complete(
      list(found.periods, (item) => {
        const period = row(item);
        return {
          key: oneOf(period.key, PERIOD_KEYS),
          now: number(period.now),
          after: number(period.after),
          ...change(period),
        };
      }),
      PERIOD_KEYS,
    ),
    verdict: {
      code: oneOf(verdict.code, VERDICT_CODES),
      text: text(verdict.text),
    },
    estimates: complete(
      list(found.estimates, (item) => {
        const estimate = row(item);
        return {
          key: oneOf(estimate.key, ESTIMATE_KEYS),
          change: number(estimate.change),
        };
      }),
      ESTIMATE_KEYS,
    ),
  };
}

/** A multi-team or search grade always names its team, moves and simulation counts. */
export function teamGrade(value: unknown): TeamGrade {
  const entry = row(value);
  const result = grade(entry);
  if (!result.simulations) throw new Error("Missing simulations");
  return {
    ...side(entry),
    ...result,
    simulations: result.simulations,
    changes: moves(entry.changes),
  };
}

export function assumption(value: unknown): ReturnAssumption {
  const found = row(value);
  return {
    ...named(found),
    returns_on: day(found.returns_on),
    source: oneOf(found.source, RETURN_SOURCES),
  };
}
