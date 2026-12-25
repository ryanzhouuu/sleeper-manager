/** Trade documents from the Worker, checked strictly so a bad one never renders as advice. */
import { exchangeIssue, type Offer, type MultiResult } from "./multi-offer";
import { savedReport, tradeValues, type SavedReport } from "./league-trades";

export const PERIOD_KEYS = ["next_two", "regular", "playoffs", "all"] as const;
export const ESTIMATE_KEYS = ["blend", "forecast", "season"] as const;
const VERDICT_CODES = [
  "helps",
  "hurts",
  "depends",
  "close",
  "tradeoff",
] as const;
const REFUSAL_CODES = [
  "roster_changed",
  "missing_estimate",
  "source_unavailable",
  "invalid_request",
] as const;
const STATES = ["queued", "running", "done", "failed"] as const;
const RETURN_SOURCES = ["yours", "espn", "assumed"] as const;
const FLIP_KINDS = ["level", "games"] as const;

export type PeriodKey = (typeof PERIOD_KEYS)[number];
export type EstimateKey = (typeof ESTIMATE_KEYS)[number];

export interface NamedPlayer {
  id: string;
  name: string;
}

export interface TradePlayer extends NamedPlayer {
  positions: string[];
  nba_team: string | null;
  injury_status: string | null;
  reserve: boolean;
}

export interface TradeTeam {
  roster_id: number;
  name: string;
  players: TradePlayer[];
}

export interface TradeSetup {
  status: "trade_setup";
  league_report?: SavedReport;
  week: number;
  last_start_week: number;
  /** The configured owner's team, which saved offers mean when they name no first team. */
  me: number;
  /** The visitor's own team, once picked in this browser. Never sent by the Worker. */
  you?: number;
  teams: TradeTeam[];
}

/** Field names match the Worker's form and the saved request. */
export interface TradeDraft {
  /** The team the result is about; absent means the owner's own. */
  my_roster_id?: number;
  their_roster_id: number;
  give: string[];
  get: string[];
  my_drops: string[];
  their_drops: string[];
  returns: Record<string, string>;
  start_week: number;
}

interface Change {
  change: number;
  low: number;
  high: number;
}

export interface Period extends Change {
  key: PeriodKey;
  now: number;
  after: number;
}

interface RosterMoves {
  dropped: NamedPlayer[];
  added: NamedPlayer[];
}

export interface ReturnAssumption extends NamedPlayer {
  returns_on: string;
  source: (typeof RETURN_SOURCES)[number];
}

export interface TradeResult {
  schema: 1;
  computed_at: string;
  /** Date the stats and schedules were read; null on older results. */
  data_from: string | null;
  start_week: number;
  me: { roster_id: number; name: string };
  them: { roster_id: number; name: string };
  give: NamedPlayer[];
  get: NamedPlayer[];
  changes: { mine: RosterMoves; theirs: RosterMoves };
  periods: Period[];
  verdict: { code: (typeof VERDICT_CODES)[number]; text: string };
  estimates: { key: EstimateKey; change: number }[];
  flips: {
    player: string;
    kind: (typeof FLIP_KINDS)[number];
    threshold: number;
    text: string;
  }[];
  assumptions: ReturnAssumption[];
  simulations?: { total: number; improved: number; unchanged: number };
  player_values?: {
    replacement: (NamedPlayer & { weekly_points: number }) | null;
    weekly_points: Record<string, number>;
    trade_values?: Record<string, number | null>;
  };
  their_change: Change;
  warnings: string[];
}

export interface TradeRefusal {
  schema: 1;
  error: {
    code: (typeof REFUSAL_CODES)[number];
    text: string;
    players: string[];
  };
}

export interface Analysis {
  id: string;
  state: (typeof STATES)[number];
  created_at: string;
  request: Offer;
  result: TradeResult | MultiResult | TradeRefusal | null;
  error: string | null;
}

export interface Trades {
  status: "trades";
  analyses: Analysis[];
}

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

function oneOf<T extends string>(value: unknown, allowed: readonly T[]): T {
  if (!allowed.includes(value as T)) throw new Error("Unknown value");
  return value as T;
}

export function day(value: unknown): string {
  const date = text(value);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) throw new Error("Invalid date");
  return date;
}

function schemaOne(value: unknown): 1 {
  if (value !== 1) throw new Error("Unsupported schema");
  return 1;
}

/** Rows keyed by a fixed vocabulary must all be present, in the order they are shown. */
function complete<K extends string, T extends { key: K }>(
  rows: T[],
  keys: readonly K[],
): T[] {
  if (rows.map(({ key }) => key).join() !== keys.join())
    throw new Error("Incomplete rows");
  return rows;
}

function named(value: unknown): NamedPlayer {
  const player = row(value);
  return { id: text(player.id), name: text(player.name) };
}

function change(value: unknown): Change {
  const found = row(value);
  return {
    change: number(found.change),
    low: number(found.low),
    high: number(found.high),
  };
}

function moves(value: unknown): RosterMoves {
  const found = row(value);
  return {
    dropped: list(found.dropped, named),
    added: list(found.added, named),
  };
}

function side(value: unknown): { roster_id: number; name: string } {
  const team = row(value);
  return { roster_id: number(team.roster_id), name: text(team.name) };
}

/** Ties count toward the denominator, never as gains or losses. */
function simulations(value: unknown) {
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
function playerValues(value: unknown, players: NamedPlayer[]) {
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

function grade(found: Row) {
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

function parseResult(
  value: unknown,
  request: Offer,
): NonNullable<Analysis["result"]> {
  const found = row(value);
  const schema = schemaOne(found.schema);
  if (found.error !== undefined) {
    const error = row(found.error);
    return {
      schema,
      error: {
        code: oneOf(error.code, REFUSAL_CODES),
        text: text(error.text),
        players: list(error.players, text),
      },
    };
  }
  const common = {
    schema,
    computed_at: text(found.computed_at),
    data_from: nullable(found.data_from ?? null, text),
    start_week: number(found.start_week),
    warnings: list(found.warnings, text),
    assumptions: list(found.assumptions, (item) => {
      const assumption = row(item);
      return {
        ...named(assumption),
        returns_on: day(assumption.returns_on),
        source: oneOf(assumption.source, RETURN_SOURCES),
      };
    }),
  };
  if ("sides" in request) {
    const grades = list(found.grades, (item) => {
      const entry = row(item);
      const result = grade(entry);
      if (!result.simulations) throw new Error("Missing simulations");
      return {
        ...side(entry),
        ...result,
        simulations: result.simulations,
        changes: moves(entry.changes),
      };
    });
    if (
      common.start_week !== request.start_week ||
      grades.length !== request.sides.length ||
      grades.some((g, i) => {
        const expected = request.sides[i];
        return (
          g.roster_id !== expected.roster_id ||
          (["give", "get"] as const).some(
            (key) =>
              g[key].length !== expected[key].length ||
              g[key].some((p, j) => p.id !== expected[key][j]),
          )
        );
      })
    )
      throw new Error("Grades do not match the offer");
    const values = playerValues(
      found.player_values,
      grades.flatMap((g) => g.give),
    );
    if (!values) throw new Error("Missing multi-team values");
    return { ...common, grades, player_values: values };
  }
  const changes = row(found.changes);
  const result = grade(found);
  return {
    ...common,
    ...result,
    me: side(found.me),
    them: side(found.them),
    player_values: playerValues(found.player_values, [
      ...result.give,
      ...result.get,
    ]),
    changes: { mine: moves(changes.mine), theirs: moves(changes.theirs) },
    flips: list(found.flips, (item) => {
      const flip = row(item);
      return {
        player: text(flip.player),
        kind: oneOf(flip.kind, FLIP_KINDS),
        threshold: number(flip.threshold),
        text: text(flip.text),
      };
    }),
    their_change: change(found.their_change),
  };
}

function parseDraft(value: unknown): Offer {
  const request = row(value);
  const common = {
    returns: Object.fromEntries(
      Object.entries(row(request.returns)).map(([id, date]) => [id, day(date)]),
    ),
    start_week: number(request.start_week),
  };
  if (request.mode === "multi") {
    const sides = list(request.sides, (item) => {
      const s = row(item);
      return {
        roster_id: number(s.roster_id),
        give: list(s.give, text),
        get: list(s.get, text),
        drops: list(s.drops, text),
      };
    });
    const issue = exchangeIssue(sides);
    if (issue) throw new Error(issue);
    return { ...common, mode: "multi", sides };
  }
  return {
    ...common,
    ...(request.my_roster_id == null
      ? {}
      : { my_roster_id: number(request.my_roster_id) }),
    their_roster_id: number(request.their_roster_id),
    give: list(request.give, text),
    get: list(request.get, text),
    my_drops: list(request.my_drops, text),
    their_drops: list(request.their_drops, text),
  };
}

export function parseTrades(value: unknown): Trades {
  const document = row(value);
  if (document.status !== "trades") throw new Error("Unknown document");
  return {
    status: "trades",
    analyses: list(document.analyses, (item) => {
      const analysis = row(item);
      const state = oneOf(analysis.state, STATES);
      const request = parseDraft(analysis.request);
      const result = nullable(analysis.result, (value) =>
        parseResult(value, request),
      );
      if (state === "done" && result === null) throw new Error("No result");
      return {
        id: text(analysis.id),
        state,
        created_at: text(analysis.created_at),
        request,
        result,
        error: nullable(analysis.error, text),
      };
    }),
  };
}

export function parseTradeSetup(value: unknown): TradeSetup {
  const document = row(value);
  if (document.status !== "trade_setup") throw new Error("Unknown document");
  const me = number(document.me);
  const teams = list(document.teams, (item) => {
    const team = row(item);
    return {
      ...side(team),
      players: list(team.players, (entry) => {
        const player = row(entry);
        return {
          ...named(player),
          positions: list(player.positions, text),
          nba_team: nullable(player.nba_team, text),
          injury_status: nullable(player.injury_status, text),
          reserve: boolean(player.reserve),
        };
      }),
    };
  });
  if (!teams.some((team) => team.roster_id === me))
    throw new Error("Unknown owner");
  return {
    status: "trade_setup",
    league_report: savedReport(document.league_report),
    week: number(document.week),
    last_start_week: number(document.last_start_week),
    me,
    teams,
  };
}

export function isUnfinished(analysis: Analysis): boolean {
  return analysis.state === "queued" || analysis.state === "running";
}
