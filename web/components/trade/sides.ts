/** Say "you" for the visitor's team and use the team's name for any other. */
import type { TradeResult } from "@/lib/trade";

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
  verb: "send" | "get" | "drop" | "add",
): string {
  return yours ? `you ${verb}` : `${name} ${verb}s`;
}
