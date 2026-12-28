/** The visual cue a player gets wherever a live roster decides what he can do. */
import type { TradePlayer, TradeTeam } from "./trade";

export type Cue = "untouchable" | "block";

export const CUE_LABELS: Record<Cue, string> = {
  untouchable: "untouchable",
  block: "on the trade block",
};

export function cueOf(player: TradePlayer | undefined): Cue | null {
  return player?.untouchable ? "untouchable" : null;
}

export function cuesIn(teams: TradeTeam[]): (id: string) => Cue | null {
  const players = new Map(
    teams.flatMap((team) => team.players.map((p) => [p.id, p] as const)),
  );
  return (id) => cueOf(players.get(id));
}
