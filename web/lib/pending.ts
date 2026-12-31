/** Trades still in league review, and the rosters shown with or without them. */
import type { Side } from "./league-trades";
import { list, nullable, number, row, team, text } from "./grade-reader";
import type { TradePlayer, TradeSetup, TradeTeam } from "./trade";

export interface PendingTrade {
  id: string;
  /** The week it should process. */
  week: number;
  sides: (Side & { drops: string[] })[];
  names: Record<string, string>;
}

export interface PendingEntry extends PendingTrade {
  entered_at: string;
  problem: string | null;
}

export interface PendingTrades {
  trades: PendingTrade[];
  /** For each processing week, only the teams that differ from today's. */
  rosters: { week: number; teams: TradeTeam[] }[];
  /** The commissioner's view; absent for everyone else. */
  entries?: PendingEntry[];
  active_limit?: number;
}

export type PendingRef = Pick<PendingTrade, "id" | "week" | "sides">;

function pendingRef(value: unknown): PendingRef {
  const trade = row(value);
  const sides = list(trade.sides, (item) => {
    const side = row(item);
    return {
      roster_id: number(side.roster_id),
      give: list(side.give, text),
      get: list(side.get, text),
      drops: list(side.drops, text),
    };
  });
  if (sides.length < 2) throw new Error("A trade needs two teams");
  return { id: text(trade.id), week: number(trade.week), sides };
}

function pendingTrade(value: unknown): PendingTrade {
  const trade = pendingRef(value);
  const names = row(row(value).names);
  const players = trade.sides.flatMap(({ give, drops }) => [...give, ...drops]);
  return {
    ...trade,
    names: Object.fromEntries(players.map((id) => [id, text(names[id])])),
  };
}

/** Results from before pending trades used none. */
export function usedTrades(value: unknown): PendingTrade[] {
  return list(value ?? [], pendingTrade);
}

/** Saved requests leave the field out when no trade counted. */
export function pendingField(value: unknown): { pending?: PendingRef[] } {
  return value === undefined ? {} : { pending: list(value, pendingRef) };
}

export function parsePending(value: unknown): PendingTrades {
  if (value === undefined) return { trades: [], rosters: [] };
  const found = row(value);
  return {
    trades: list(found.trades, pendingTrade),
    rosters: list(found.rosters, (item) => {
      const { week, teams } = row(item);
      return { week: number(week), teams: list(teams, team) };
    }),
    ...(found.entries === undefined
      ? {}
      : {
          entries: list(found.entries, (item) => ({
            ...pendingTrade(item),
            entered_at: text(row(item).entered_at),
            problem: nullable(row(item).problem, text),
          })),
          active_limit: number(found.active_limit),
        }),
  };
}

/** The commissioner's new list, as the Worker answers after a change. */
export function parseSaved(value: unknown): PendingTrades {
  return parsePending(row(row(value).pending));
}

/** The trades that have processed by a start week. */
export function countedTrades(
  setup: TradeSetup,
  week: number,
  on: boolean,
): PendingTrade[] {
  return on ? setup.pending.trades.filter((trade) => trade.week <= week) : [];
}

/** Say how many trades the shown rosters count. The commissioner's total includes ones that no longer work. */
export function pendingStatus(
  setup: TradeSetup,
  week: number,
  on: boolean,
): string {
  const { trades, entries = trades } = setup.pending;
  const total = entries.length;
  const counted = countedTrades(setup, week, on).length;
  if (total === 0) return "no pending trades";
  const noun = total === 1 ? "pending trade" : "pending trades";
  if (counted === 0) return `${total} ${noun}, not counted`;
  return counted === total
    ? `${total} ${noun} counted`
    : `${counted} of ${total} ${noun} counted`;
}

/** What to ask the Worker for; it decides which trades count. */
export function usesPending(setup: TradeSetup, on: boolean): boolean {
  return on && setup.pending.trades.length > 0;
}

/** The setup with that week's rosters, so everything that reads teams follows the switch. */
export function shownSetup(
  setup: TradeSetup,
  week: number,
  on: boolean,
): TradeSetup {
  const { trades, rosters } = setup.pending;
  if (!on || trades.length === 0) return setup;
  const changed = rosters.findLast((item) => item.week <= week)?.teams ?? [];
  const later = trades.filter((trade) => trade.week > week);
  return {
    ...setup,
    teams: setup.teams.map((today) => {
      const shown =
        changed.find(({ roster_id }) => roster_id === today.roster_id) ?? today;
      const here = new Set(today.players.map(({ id }) => id));
      return {
        ...shown,
        players: shown.players.map((player) => ({
          ...player,
          ...(here.has(player.id) ? {} : { pending: true as const }),
          ...leavingWeek(player, shown.roster_id, later),
        })),
      };
    }),
  };
}

function leavingWeek(
  { id }: TradePlayer,
  rosterId: number,
  later: PendingTrade[],
): { leaving?: number } {
  const trade = later.find(({ sides }) =>
    sides.some(
      ({ roster_id, give, drops }) =>
        roster_id === rosterId && (give.includes(id) || drops.includes(id)),
    ),
  );
  return trade ? { leaving: trade.week } : {};
}

/** How pending trades move a player on the shown rosters. */
export function pendingNotes({ pending, leaving }: TradePlayer): string[] {
  return [
    ...(pending ? ["pending"] : []),
    ...(leaving === undefined ? [] : [`leaving week ${leaving}`]),
  ];
}

export function sameTrades(a: PendingRef[], b: PendingRef[]): boolean {
  const canonical = (trades: PendingRef[]) =>
    trades
      .map(({ id, week, sides }) =>
        JSON.stringify([
          id,
          week,
          sides.map((s) => [s.roster_id, s.give, s.get, s.drops]),
        ]),
      )
      .sort()
      .join();
  return canonical(a) === canonical(b);
}

const PENDING_KEY = "trade-pending";

/** Storage can be blocked, which only means the choice lasts until the page closes. */
export function savedPending(): boolean {
  try {
    return localStorage.getItem(PENDING_KEY) !== "false";
  } catch {
    return true;
  }
}

export function savePending(on: boolean): void {
  try {
    localStorage.setItem(PENDING_KEY, String(on));
  } catch {
    return;
  }
}
