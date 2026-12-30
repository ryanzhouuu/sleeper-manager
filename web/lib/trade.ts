/** Trade documents from the Worker, checked strictly so a bad one never renders as advice. */
import type { RanBy } from "./format";
import { exchangeIssue, type Offer, type MultiResult } from "./multi-offer";
import { savedReport, type SavedReport } from "./league-trades";
import {
  parsePending,
  pendingField,
  usedTrades,
  type PendingRef,
  type PendingTrade,
  type PendingTrades,
} from "./pending";
import {
  assumption,
  boolean,
  change,
  day,
  grade,
  list,
  moves,
  named,
  nullable,
  number,
  oneOf,
  playerValues,
  row,
  schemaOne,
  side,
  team,
  teamGrade,
  text,
  type ESTIMATE_KEYS,
  type PERIOD_KEYS,
  type RETURN_SOURCES,
  type VERDICT_CODES,
} from "./grade-reader";

export { ESTIMATE_KEYS, PERIOD_KEYS } from "./grade-reader";
export {
  boolean,
  day,
  list,
  nullable,
  number,
  row,
  text,
} from "./grade-reader";

const REFUSAL_CODES = [
  "roster_changed",
  "missing_estimate",
  "source_unavailable",
  "invalid_request",
] as const;
export const STATES = ["queued", "running", "done", "failed"] as const;
const FLIP_KINDS = ["level", "games"] as const;

export type PeriodKey = (typeof PERIOD_KEYS)[number];
export type EstimateKey = (typeof ESTIMATE_KEYS)[number];

export interface NamedPerson {
  id: string;
  name: string;
}

export interface NamedPlayer {
  id: string;
  name: string;
}

export interface TradePlayer extends NamedPlayer {
  positions: string[];
  nba_team: string | null;
  injury_status: string | null;
  reserve: boolean;
  /** His manager will not trade him, so searches leave him out. */
  untouchable: boolean;
  /** His own team lists him on its Sleeper trade block. */
  on_block: boolean;
  /** Set only on shown rosters: he arrived in a pending trade. */
  pending?: true;
  /** Set only on shown rosters: the week a later pending trade moves him. */
  leaving?: number;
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
  /** The signed-in person's team, which offers mean when they name no first team. */
  me: number;
  /** The team shown as "you", which is always `me`. */
  you: number;
  /** Whether Sleeper gave its trade block; without it nobody is `on_block`. */
  trade_block: boolean;
  /** Whether this person can search. */
  finder_enabled?: boolean;
  teams: TradeTeam[];
  pending: PendingTrades;
}

/** Field names match the Worker's form and the saved request. */
export interface TradeDraft {
  /** The team the result is about; absent means the signed-in person's own. */
  my_roster_id?: number;
  their_roster_id: number;
  give: string[];
  get: string[];
  my_drops: string[];
  their_drops: string[];
  returns: Record<string, string>;
  start_week: number;
  /** The trades in review that a saved request counted. */
  pending?: PendingRef[];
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

export interface RosterMoves {
  dropped: NamedPlayer[];
  added: NamedPlayer[];
  /** How many of these players must move to IR; absent on older results. */
  reserve?: { count: number; options: NamedPlayer[] };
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
  /** The trades in review this result assumes. */
  pending: PendingTrade[];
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
  /** Earliest first; empty for offers saved before accounts. */
  by: RanBy[];
}

export interface Trades {
  status: "trades";
  analyses: Analysis[];
  /** Everyone who has analyzed an offer. Only the commissioner gets this. */
  people?: NamedPerson[];
}

export function parseRefusal(value: unknown): TradeRefusal {
  const found = row(value);
  const error = row(found.error);
  return {
    schema: schemaOne(found.schema),
    error: {
      code: oneOf(error.code, REFUSAL_CODES),
      text: text(error.text),
      players: list(error.players, text),
    },
  };
}

function parseResult(
  value: unknown,
  request: Offer,
): NonNullable<Analysis["result"]> {
  const found = row(value);
  const schema = schemaOne(found.schema);
  if (found.error !== undefined) return parseRefusal(found);
  const common = {
    schema,
    computed_at: text(found.computed_at),
    data_from: nullable(found.data_from ?? null, text),
    start_week: number(found.start_week),
    warnings: list(found.warnings, text),
    assumptions: list(found.assumptions, assumption),
    pending: usedTrades(found.pending),
  };
  if ("sides" in request) {
    const grades = list(found.grades, teamGrade);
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

export function parseDraft(value: unknown): Offer {
  const request = row(value);
  const common = {
    returns: Object.fromEntries(
      Object.entries(row(request.returns)).map(([id, date]) => [id, day(date)]),
    ),
    start_week: number(request.start_week),
    ...pendingField(request.pending),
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

export function ranByList(value: unknown): RanBy[] {
  return list(value, (item) => {
    const run = row(item);
    return {
      name: text(run.name),
      you: boolean(run.you),
      ran_at: text(run.ran_at),
    };
  });
}

export function parseAnalysis(value: unknown): Analysis {
  const analysis = row(value);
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
    by: ranByList(analysis.by),
  };
}

export function parseTrades(value: unknown): Trades {
  const document = row(value);
  if (document.status !== "trades") throw new Error("Unknown document");
  return {
    status: "trades",
    analyses: list(document.analyses, parseAnalysis),
    ...(document.people === undefined
      ? {}
      : { people: list(document.people, named) }),
  };
}

export function parseTradeSetup(value: unknown): TradeSetup {
  const document = row(value);
  if (document.status !== "trade_setup") throw new Error("Unknown document");
  const me = number(document.me);
  const teams = list(document.teams, team);
  if (!teams.some((team) => team.roster_id === me))
    throw new Error("Unknown team");
  return {
    status: "trade_setup",
    league_report: savedReport(document.league_report),
    week: number(document.week),
    last_start_week: number(document.last_start_week),
    me,
    you: me,
    trade_block: boolean(document.trade_block),
    ...(document.finder_enabled === undefined
      ? {}
      : { finder_enabled: boolean(document.finder_enabled) }),
    teams,
    pending: parsePending(document.pending),
  };
}

export function isUnfinished({ state }: Pick<Analysis, "state">): boolean {
  return state === "queued" || state === "running";
}
