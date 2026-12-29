/** The weekly plan as the Worker's separate steps, choices and follow-ups. */
import {
  array,
  flag,
  instant,
  member,
  nullableInstant,
  nullableNumber,
  nullableString,
  number,
  record,
  string,
} from "./document-fields";

const STATUSES = [
  "action_required",
  "no_action",
  "degraded",
  "blocked",
] as const;
const MOVES = ["start", "bench", "swap", "move"] as const;
const SCORES = ["lock", "pass"] as const;

export interface PlanPlayer {
  name: string;
  image_url: string | null;
}

export interface MoveStep {
  kind: (typeof MOVES)[number];
  player: PlanPlayer;
  /** Who makes way, or trades places. */
  other: PlanPlayer | null;
  slot: string | null;
  from_slot: string | null;
  deadline: Date;
}

/** Shares of simulated weeks each side wins; ties count for neither. */
interface ScoreStep {
  player: PlanPlayer;
  score: number;
  confidence: number | null;
  alternative_confidence: number | null;
  alternative_expected: number | null;
  deadline: Date;
}

export interface LockStep extends ScoreStep {
  kind: "lock";
  slot: string;
}

export interface PassStep extends ScoreStep {
  kind: "pass";
  /** Whether the player keeps a starting slot, so the game stays lockable. */
  stays: boolean;
}

export type PlanStep = MoveStep | LockStep | PassStep;

/** A final too close to call. Without a slot, nothing in the lineup can take it. */
export interface PlanChoice {
  player: PlanPlayer;
  score: number | null;
  deadline: Date | null;
  slot: string | null;
  lock_confidence: number | null;
  pass_confidence: number | null;
  lock_vs_best_pass_confidence: number | null;
  lock_expected: number | null;
  pass_expected: number | null;
  best_pass_expected: number | null;
  lock_win_chance: number | null;
  pass_win_chance: number | null;
  partners: string[];
}

export interface PlanReview {
  deadline: Date;
  /** A null name means the slot goes back to empty. */
  restore: { name: string | null; slot: string }[];
  forfeits: string[];
}

export interface PlanAdvice {
  status: (typeof STATUSES)[number];
  deadline: Date | null;
  steps: PlanStep[];
  choices: PlanChoice[];
  reviews: PlanReview[];
  forfeited: string[];
  notes: string[];
  blocked: string[];
}

export function planAdvice(value: unknown): PlanAdvice {
  const fields = record(value);
  return {
    status: member(fields.status, STATUSES) as PlanAdvice["status"],
    deadline: nullableInstant(fields.deadline),
    steps: array(fields.steps).map(step),
    choices: array(fields.choices).map(choice),
    reviews: array(fields.reviews).map(review),
    forfeited: array(fields.forfeited).map(string),
    notes: array(fields.notes).map(string),
    blocked: array(fields.blocked).map(string),
  };
}

function step(value: unknown): PlanStep {
  const fields = record(value);
  const kind = member(fields.kind, [...MOVES, ...SCORES]) as PlanStep["kind"];
  const shared = {
    player: player(fields.player),
    deadline: instant(fields.deadline),
  };
  if (kind !== "lock" && kind !== "pass") {
    return {
      ...shared,
      kind,
      other: fields.other === null ? null : player(fields.other),
      slot: nullableString(fields.slot),
      from_slot: nullableString(fields.from_slot),
    };
  }
  const score = {
    ...shared,
    score: number(fields.score),
    confidence: nullableNumber(fields.confidence),
    alternative_confidence: nullableNumber(fields.alternative_confidence),
    alternative_expected: nullableNumber(fields.alternative_expected),
  };
  return kind === "lock"
    ? { ...score, kind, slot: string(fields.slot) }
    : { ...score, kind, stays: flag(fields.stays) };
}

function choice(value: unknown): PlanChoice {
  const fields = record(value);
  return {
    player: player(fields.player),
    score: nullableNumber(fields.score),
    deadline: nullableInstant(fields.deadline),
    slot: nullableString(fields.slot),
    lock_confidence: nullableNumber(fields.lock_confidence),
    pass_confidence: nullableNumber(fields.pass_confidence),
    lock_vs_best_pass_confidence: nullableNumber(
      fields.lock_vs_best_pass_confidence,
    ),
    lock_expected: nullableNumber(fields.lock_expected),
    pass_expected: nullableNumber(fields.pass_expected),
    best_pass_expected: nullableNumber(fields.best_pass_expected),
    lock_win_chance: nullableNumber(fields.lock_win_chance),
    pass_win_chance: nullableNumber(fields.pass_win_chance),
    partners: array(fields.partners).map(string),
  };
}

function review(value: unknown): PlanReview {
  const fields = record(value);
  return {
    deadline: instant(fields.deadline),
    restore: array(fields.restore).map((item) => {
      const { name, slot } = record(item);
      return { name: nullableString(name), slot: string(slot) };
    }),
    forfeits: array(fields.forfeits).map(string),
  };
}

function player(value: unknown): PlanPlayer {
  const fields = record(value);
  return {
    name: string(fields.name),
    image_url: nullableString(fields.image_url),
  };
}
