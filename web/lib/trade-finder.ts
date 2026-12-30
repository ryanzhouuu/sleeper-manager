/** Trade searches from the Worker; a damaged offer rejects the whole result. */
import {
  assumption,
  boolean,
  list,
  nullable,
  number,
  oneOf,
  playerValues,
  row,
  schemaOne,
  teamGrade,
  text,
} from "./grade-reader";
import type { MultiResult, TeamGrade } from "./multi-offer";
import { usedTrades } from "./pending";
import { parseDraft, parseRefusal, STATES } from "./trade";
import type { Analysis, TradeDraft, TradeRefusal, TradeResult } from "./trade";

export const FITS = ["strong", "good"] as const;
export type Fit = (typeof FITS)[number];

export interface FinderOffer extends Pick<
  TradeResult,
  "assumptions" | "warnings"
> {
  /** Always names the searching team, which the Worker leaves out for the commissioner's. */
  draft: TradeDraft;
  /** The searching team first. */
  grades: [TeamGrade, TeamGrade];
  fit: Fit;
  /** Offers that share a group are versions of one deal. */
  group: string;
  totals: { give: number; get: number };
  /** Package value gap as a percentage of the larger package. */
  disparity: number;
}

export interface FinderResult extends Pick<
  MultiResult,
  | "schema"
  | "computed_at"
  | "start_week"
  | "warnings"
  | "player_values"
  | "pending"
> {
  data_from: string;
  screened: number;
  verified: number;
  incomplete: boolean;
  offers: FinderOffer[];
}

export interface FinderJob {
  status: "trade_finder";
  id: string;
  state: Analysis["state"];
  created_at: string;
  result: FinderResult | TradeRefusal | null;
  error: string | null;
}

export function parseFinder(value: unknown): FinderJob {
  const job = row(value);
  if (job.status !== "trade_finder") throw new Error("Unknown document");
  const id = text(job.id);
  if (!/^[0-9a-f]{32}$/.test(id)) throw new Error("Invalid search id");
  const state = oneOf(job.state, STATES);
  const result = nullable(job.result, parseOutcome);
  const error = nullable(job.error, text);
  if (
    (state === "done") !== (result !== null) ||
    (state === "failed") !== (error !== null)
  )
    throw new Error("Inconsistent search");
  return {
    status: "trade_finder",
    id,
    state,
    created_at: text(job.created_at),
    result,
    error,
  };
}

function parseOutcome(value: unknown): FinderResult | TradeRefusal {
  const found = row(value);
  if (found.error !== undefined) return parseRefusal(found);
  const start_week = number(found.start_week);
  const offers = list(found.offers, (item) => parseOffer(item, start_week));
  const screened = count(found.screened);
  const verified = count(found.verified);
  if (verified > screened || offers.length > verified)
    throw new Error("Invalid search counts");
  const values = playerValues(
    found.player_values,
    offers.flatMap(({ grades: [mine] }) => [...mine.give, ...mine.get]),
  );
  if (
    !values?.trade_values ||
    Object.values(values.trade_values).includes(null)
  )
    throw new Error("Missing player values");
  return {
    schema: schemaOne(found.schema),
    computed_at: text(found.computed_at),
    data_from: text(found.data_from),
    start_week,
    warnings: list(found.warnings, text),
    player_values: values,
    screened,
    verified,
    incomplete: boolean(found.incomplete),
    offers,
    pending: usedTrades(found.pending),
  };
}

function parseOffer(value: unknown, startWeek: number): FinderOffer {
  const found = row(value);
  const draft = parseDraft(found.draft);
  const [mine, theirs, ...others] = list(found.grades, teamGrade);
  if ("sides" in draft || !mine || !theirs || others.length)
    throw new Error("An offer needs two teams");
  if (
    draft.start_week !== startWeek ||
    draft.my_drops.length + draft.their_drops.length > 0 ||
    Object.keys(draft.returns).length > 0 ||
    (draft.my_roster_id ?? mine.roster_id) !== mine.roster_id ||
    mine.roster_id === theirs.roster_id ||
    draft.their_roster_id !== theirs.roster_id ||
    !names(mine.give, draft.give) ||
    !names(mine.get, draft.get) ||
    !names(theirs.give, draft.get) ||
    !names(theirs.get, draft.give) ||
    mine.simulations.total !== theirs.simulations.total
  )
    throw new Error("Grades do not match the offer");
  const totals = row(found.totals);
  const give = number(totals.give);
  const get = number(totals.get);
  const disparity = number(found.disparity);
  const group = text(found.group);
  if (give <= 0 || get <= 0 || disparity < 0 || disparity > 25 || !group)
    throw new Error("Invalid package values");
  return {
    draft: { ...draft, my_roster_id: mine.roster_id },
    grades: [mine, theirs],
    fit: oneOf(found.fit, FITS),
    group,
    totals: { give, get },
    disparity,
    assumptions: list(found.assumptions, assumption),
    warnings: list(found.warnings, text),
  };
}

function names(players: { id: string }[], ids: string[]): boolean {
  return (
    ids.length > 0 &&
    ids.length === players.length &&
    ids.every((id, index) => players[index].id === id)
  );
}

function count(value: unknown): number {
  const total = number(value);
  if (!Number.isSafeInteger(total) || total < 0)
    throw new Error("Invalid count");
  return total;
}
