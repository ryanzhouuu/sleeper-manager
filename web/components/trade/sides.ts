/** Say "you" for the visitor's team and use the team's name for any other. */
import type { NamedPlayer, RosterMoves, TradeResult } from "@/lib/trade";

export interface NamedSide {
  name: string;
  yours: boolean;
}

export interface Sides {
  first: NamedSide;
  second: NamedSide;
}

export function resultSides({ me, them }: TradeResult, you?: number): Sides {
  return {
    first: { name: me.name, yours: me.roster_id === you },
    second: { name: them.name, yours: them.roster_id === you },
  };
}

export function teamName({ name, yours }: NamedSide): string {
  return yours ? "your team" : name;
}

export function did(
  { name, yours }: NamedSide,
  verb: "send" | "get" | "drop" | "add" | "move",
): string {
  return yours ? `you ${verb}` : `${name} ${verb}s`;
}

/** Who must move to IR, leaving the choice to the manager when several players could. */
export function reserveMove({ reserve }: RosterMoves): string | null {
  if (!reserve?.count) return null;
  const { count, options } = reserve;
  if (count === options.length) return `${ALL.format(names(options))} to IR`;
  const several = count === 1 ? "one" : String(count);
  return `${several} of ${ANY.format(names(options))} to IR`;
}

const ALL = new Intl.ListFormat("en-US");
const ANY = new Intl.ListFormat("en-US", { type: "disjunction" });

function names(players: NamedPlayer[]): string[] {
  return players.map(({ name }) => name);
}
