/** How the trade tools are used; only the commissioner can read any of this. */
import {
  boolean,
  list,
  named,
  nullable,
  number,
  oneOf,
  row,
  text,
} from "./grade-reader";
import { read, type Loaded } from "./loaded";
import { STATES, type NamedPerson, type NamedPlayer } from "./trade";

export const RANGES = ["week", "season"] as const;
export type Range = (typeof RANGES)[number];
export const TOOLS = ["offer", "search"] as const;
export type Tool = (typeof TOOLS)[number];

export interface PersonUsage extends NamedPerson {
  offers: number;
  offer_seconds: number;
  searches: number;
  search_seconds: number;
}

/** What a run asked for; both sides are empty when more than two teams trade. */
interface Deal {
  tool: Tool;
  teams: number;
  give: NamedPlayer[];
  get: NamedPlayer[];
}

export interface Failure extends Deal {
  name: string;
  ran_at: string;
  reason: string | null;
}

export interface Summary {
  range: Range;
  /** The league's zone, which every time on the page uses. */
  timezone: string;
  offers: number;
  searches: number;
  failed: number;
  compute_seconds: number;
  /** Player value updates, which nobody chooses to start. */
  value_seconds: number;
  people: PersonUsage[];
  waits: {
    tool: Tool;
    typical_seconds: number | null;
    longest_seconds: number | null;
    failed: number;
  }[];
  failures: Failure[];
  wanted: (NamedPlayer & { people: number; times: number })[];
}

export interface UsageRun extends Deal {
  id: string;
  name: string;
  you: boolean;
  ran_at: string;
  state: (typeof STATES)[number];
  error: string | null;
  /** Null until it finishes, or when the person's own team is not in the deal. */
  outcome: { change: number } | { deals: number } | { refused: true } | null;
}

export interface Runs {
  runs: UsageRun[];
  /** Everyone who has run anything. */
  people: NamedPerson[];
  more: boolean;
}

export interface RunFilter {
  /** Empty means everyone. */
  member: string;
  /** Empty means both tools. */
  tool: Tool | "";
}

export function fetchAnalytics(range: Range): Promise<Loaded<Summary>> {
  const query = new URLSearchParams({ range });
  return read(`/manage/api/analytics?${query}`, "analytics", parseAnalytics);
}

export function fetchRuns({
  member,
  tool,
  page,
}: RunFilter & { page: number }): Promise<Loaded<Runs>> {
  const query = new URLSearchParams({ member, tool, page: String(page) });
  return read(`/manage/api/runs?${query}`, "runs", parseRuns);
}

export function parseAnalytics(value: unknown): Summary {
  const found = row(value);
  return {
    range: oneOf(found.range, RANGES),
    timezone: zone(found.timezone),
    offers: number(found.offers),
    searches: number(found.searches),
    failed: number(found.failed),
    compute_seconds: number(found.compute_seconds),
    value_seconds: number(found.value_seconds),
    people: list(found.people, (item) => {
      const person = row(item);
      return {
        ...named(person),
        offers: number(person.offers),
        offer_seconds: number(person.offer_seconds),
        searches: number(person.searches),
        search_seconds: number(person.search_seconds),
      };
    }),
    waits: list(found.waits, (item) => {
      const wait = row(item);
      return {
        tool: oneOf(wait.tool, TOOLS),
        typical_seconds: nullable(wait.typical_seconds, number),
        longest_seconds: nullable(wait.longest_seconds, number),
        failed: number(wait.failed),
      };
    }),
    failures: list(found.failures, (item) => {
      const failure = row(item);
      return {
        ...deal(failure),
        name: text(failure.name),
        ran_at: text(failure.ran_at),
        reason: nullable(failure.reason, text),
      };
    }),
    wanted: list(found.wanted, (item) => {
      const player = row(item);
      return {
        ...named(player),
        people: number(player.people),
        times: number(player.times),
      };
    }),
  };
}

export function parseRuns(value: unknown): Runs {
  const found = row(value);
  return {
    runs: list(found.runs, (item) => {
      const run = row(item);
      return {
        ...deal(run),
        id: text(run.id),
        name: text(run.name),
        you: boolean(run.you),
        ran_at: text(run.ran_at),
        state: oneOf(run.state, STATES),
        error: nullable(run.error, text),
        outcome: nullable(run.outcome, outcome),
      };
    }),
    people: list(found.people, named),
    more: boolean(found.more),
  };
}

function deal(found: Record<string, unknown>): Deal {
  return {
    tool: oneOf(found.tool, TOOLS),
    teams: number(found.teams),
    give: list(found.give, named),
    get: list(found.get, named),
  };
}

function outcome(value: unknown): NonNullable<UsageRun["outcome"]> {
  const found = row(value);
  if (found.refused === true) return { refused: true };
  if (found.deals !== undefined) return { deals: number(found.deals) };
  return { change: number(found.change) };
}

/** An unknown zone would throw later, while the page renders. */
function zone(value: unknown): string {
  const name = text(value);
  new Intl.DateTimeFormat("en-US", { timeZone: name });
  return name;
}

export type Column = "offers" | "searches" | "compute";

export function computeSeconds(person: PersonUsage): number {
  return person.offer_seconds + person.search_seconds;
}

export function sortPeople(
  people: PersonUsage[],
  column: Column,
): PersonUsage[] {
  const amount = (person: PersonUsage) =>
    column === "compute" ? computeSeconds(person) : person[column];
  return people.toSorted(
    (a, b) => amount(b) - amount(a) || a.name.localeCompare(b.name),
  );
}

/** One wait, exact enough to compare: "28 sec", "1 min 12", "7 min". */
export function duration(seconds: number): string {
  const total = Math.round(seconds);
  const rest = total % 60;
  if (total < 60) return `${total} sec`;
  return `${Math.floor(total / 60)} min${rest ? ` ${rest}` : ""}`;
}

/** A compute total, which is only a guide, so whole minutes are enough. */
export function minutes(seconds: number): string {
  if (seconds <= 0) return "0 min";
  return seconds < 60 ? "under 1 min" : `${Math.round(seconds / 60)} min`;
}

function exchange({ give, get }: Pick<Deal, "give" | "get">): string {
  const names = (players: NamedPlayer[]) =>
    players.map(({ name }) => name).join(", ");
  return [names(give), names(get) && `for ${names(get)}`]
    .filter(Boolean)
    .join(" ");
}

function searched(run: Deal): string {
  return `${run.give.length > 0 ? "sending " : ""}${exchange(run)}`;
}

export function runTitle(run: Deal): string {
  if (run.teams > 2) return `${run.teams}-team trade`;
  return run.tool === "search" ? `deals ${searched(run)}` : exchange(run);
}

const REASONS: Record<string, string> = {
  timed_out: "timed out",
  not_queued: "could not be started",
  bad_output: "returned something unreadable",
};

export function failureText(failure: Failure): string {
  const what =
    failure.tool === "search"
      ? `search ${searched(failure)}`
      : failure.teams > 2
        ? runTitle(failure)
        : `offer of ${runTitle(failure)}`;
  const reason = REASONS[failure.reason ?? ""] ?? "stopped unexpectedly";
  return `${failure.name}’s ${what} ${reason}.`;
}
