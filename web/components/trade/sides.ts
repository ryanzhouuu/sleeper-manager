/** Say "you" for the owner's team and use the team's name for any other. */
import type { TradeResult } from "@/lib/trade";

export interface NamedSide {
  name: string;
  owner: boolean;
}

export interface Sides {
  first: NamedSide;
  second: NamedSide;
}

export function resultSides({ me, them }: TradeResult, owner: number): Sides {
  return {
    first: { name: me.name, owner: me.roster_id === owner },
    second: { name: them.name, owner: them.roster_id === owner },
  };
}

export function teamName({ name, owner }: NamedSide): string {
  return owner ? "your team" : name;
}

export function did(
  { name, owner }: NamedSide,
  verb: "send" | "get" | "drop" | "add",
): string {
  return owner ? `you ${verb}` : `${name} ${verb}s`;
}
