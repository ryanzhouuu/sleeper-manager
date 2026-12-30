/** The commissioner's form for one trade in review. The Worker checks every save again. */
import type { Loaded } from "./loaded";
import {
  currentSides,
  exchangeIssue,
  withoutTeam,
  type MultiDraft,
} from "./multi-offer";
import type { PendingEntry, PendingTrade, PendingTrades } from "./pending";
import type { TradeSetup, TradeTeam } from "./trade";

export const MAX_PENDING = 5;

export interface EntryDraft {
  /** Absent until the trade is saved. */
  id?: string;
  week: number;
  sides: MultiDraft["sides"];
}

export interface Editing {
  draft: EntryDraft | null;
  /** The trade waiting for a yes before it is deleted. */
  deleting: string | null;
  saving: boolean;
  message: string | null;
}

export const IDLE: Editing = {
  draft: null,
  deleting: null,
  saving: false,
  message: null,
};

export function afterAnswer(
  editing: Editing,
  answer: Loaded<PendingTrades>,
): Editing {
  return answer.status === "ok"
    ? IDLE
    : { ...editing, saving: false, message: answer.message };
}

function emptySide(roster_id: number): EntryDraft["sides"][number] {
  return { roster_id, give: [], get: [], drops: [] };
}

export function emptyEntry(setup: TradeSetup): EntryDraft {
  const other = setup.teams.find((team) => team.roster_id !== setup.me);
  return {
    week: setup.week,
    sides: [setup.me, ...(other ? [other.roster_id] : [])].map(emptySide),
  };
}

export function editEntry(
  setup: TradeSetup,
  { id, week, sides }: PendingEntry,
): EntryDraft {
  return withEntry(setup, { id, week: Math.max(week, setup.week), sides });
}

export function entryWeeks({ week, last_start_week }: TradeSetup): number[] {
  return Array.from(
    { length: Math.max(last_start_week - week, 0) + 1 },
    (_, index) => week + index,
  );
}

/** Keep only players who are on their team once the earlier trades process. */
export function withEntry(setup: TradeSetup, draft: EntryDraft): EntryDraft {
  const teams = rostersFor(setup, draft);
  return { ...draft, sides: currentSides(draft.sides, teams) };
}

export function addEntryTeam(draft: EntryDraft, rosterId: number): EntryDraft {
  return { ...draft, sides: [...draft.sides, emptySide(rosterId)] };
}

export function changeTeam(
  draft: EntryDraft,
  from: number,
  to: number,
): EntryDraft {
  const place = draft.sides.findIndex(({ roster_id }) => roster_id === from);
  return {
    ...draft,
    sides: withoutTeam(draft.sides, from).toSpliced(place, 0, emptySide(to)),
  };
}

/** Trades the Worker leaves out do not move anyone. */
function usable({ pending }: TradeSetup): PendingEntry[] {
  const ids = new Set(pending.trades.map(({ id }) => id));
  return (pending.entries ?? []).filter(({ id }) => ids.has(id));
}

/** A new trade goes last in its week. Entry times compare as text, since dates drop microseconds. */
function before(setup: TradeSetup, { id, week }: EntryDraft): PendingEntry[] {
  const entered = setup.pending.entries?.find((e) => e.id === id)?.entered_at;
  return usable(setup).filter(
    (entry) =>
      entry.id !== id &&
      (entry.week < week ||
        (entry.week === week &&
          (entered === undefined || entry.entered_at < entered))),
  );
}

/** Every roster after the trades that process before this one. */
export function rostersFor(setup: TradeSetup, draft: EntryDraft): TradeTeam[] {
  return before(setup, draft).reduce(afterTrade, setup.teams);
}

function afterTrade(teams: TradeTeam[], { sides }: PendingTrade): TradeTeam[] {
  const players = new Map(
    teams.flatMap((team) => team.players.map((p) => [p.id, p] as const)),
  );
  return teams.map((team) => {
    const side = sides.find(({ roster_id }) => roster_id === team.roster_id);
    if (!side) return team;
    const gone = new Set([...side.give, ...side.drops]);
    return {
      ...team,
      players: [
        ...team.players.filter(({ id }) => !gone.has(id)),
        ...side.get.flatMap((id) => {
          const player = players.get(id);
          return player
            ? [{ ...player, reserve: false, pending: true as const }]
            : [];
        }),
      ],
    };
  });
}

export function entryIssue({ sides }: EntryDraft): string | null {
  return exchangeIssue(sides, { teams: 2, oneWay: true });
}

/** Teams that grow past the active limit. An open reserve spot can still save them a drop. */
export function teamsOverLimit(setup: TradeSetup, draft: EntryDraft): number[] {
  const limit = setup.pending.active_limit ?? Infinity;
  const teams = rostersFor(setup, draft);
  return draft.sides
    .filter(({ roster_id, give, get }) => {
      const active =
        teams
          .find((team) => team.roster_id === roster_id)
          ?.players.filter(({ reserve }) => !reserve) ?? [];
      const sent = active.filter(({ id }) => give.includes(id)).length;
      return get.length > sent && active.length - sent + get.length > limit;
    })
    .map(({ roster_id }) => roster_id);
}

/** Later trades that send a player this one delivers, directly or through another. */
export function dependents(setup: TradeSetup, id: string): PendingEntry[] {
  const entries = usable(setup);
  const place = entries.findIndex((entry) => entry.id === id);
  if (place < 0) return [];
  const delivered = new Set<string>();
  const deliver = ({ sides }: PendingEntry) =>
    sides.forEach(({ roster_id, get }) =>
      get.forEach((player) => delivered.add(`${roster_id}:${player}`)),
    );
  deliver(entries[place]);
  return entries.slice(place + 1).filter((entry) => {
    const needs = entry.sides.some(({ roster_id, give }) =>
      give.some((player) => delivered.has(`${roster_id}:${player}`)),
    );
    if (needs) deliver(entry);
    return needs;
  });
}
