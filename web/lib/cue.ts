/** The visual cue a player gets wherever a live roster decides what he can do. */
import { list, row, text } from "./grade-reader";
import type { TradePlayer, TradeSetup, TradeTeam } from "./trade";

export type Cue = "untouchable" | "block";

export const CUE_LABELS: Record<Cue, string> = {
  untouchable: "untouchable",
  block: "on the trade block",
};

export function cueOf(player: TradePlayer | undefined): Cue | null {
  if (player?.untouchable) return "untouchable";
  return player?.on_block ? "block" : null;
}

export function cuesIn(teams: TradeTeam[]): (id: string) => Cue | null {
  const players = new Map(
    teams.flatMap((team) => team.players.map((p) => [p.id, p] as const)),
  );
  return (id) => cueOf(players.get(id));
}

/** The signed-in person's marks, as the Worker answers after saving one. */
export function parseUntouchables(value: unknown): string[] {
  return list(row(value).players, text);
}

/** Marks belong to one manager, so only the signed-in person's team changes. */
export function withUntouchables(
  setup: TradeSetup,
  players: string[],
): TradeSetup {
  const marked = (teams: TradeTeam[]) =>
    teams.map((team) =>
      team.roster_id === setup.me
        ? {
            ...team,
            players: team.players.map((player) => ({
              ...player,
              untouchable: players.includes(player.id),
            })),
          }
        : team,
    );
  const rosters = setup.pending.rosters.map(({ week, teams }) => ({
    week,
    teams: marked(teams),
  }));
  return {
    ...setup,
    teams: marked(setup.teams),
    pending: { ...setup.pending, rosters },
  };
}
