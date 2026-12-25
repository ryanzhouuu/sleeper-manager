/** One player's season, scored by the Worker under the league's rules. */
import { boolean, day, list, nullable, number, row, text } from "./trade";

/** Grid columns after the game itself, in display order. */
export const STATS = [
  ["fantasy", "fpts"],
  ["min", "min"],
  ["pts", "pts"],
  ["reb", "reb"],
  ["ast", "ast"],
  ["stl", "stl"],
  ["blk", "blk"],
  ["to", "to"],
  ["tpm", "3pm"],
] as const;
type Stat = (typeof STATS)[number][0];

export interface LoggedGame {
  date: string;
  week: number;
  opponent: string;
  away: boolean;
  /** Null when he did not play. */
  played: Record<Stat, number> | null;
}

export interface GameLog {
  status: "game_log";
  player: string;
  /** Newest first. */
  games: LoggedGame[];
}

const TONES = ["poor", "fair", "good", "great", "elite"] as const;

/**
 * Where each tone after "poor" starts. Zero steals or blocks is only "fair",
 * since that is a normal game for most players.
 */
const BOUNDS: Record<Stat, [number, number, number, number]> = {
  fantasy: [20, 30, 40, 50],
  min: [15, 25, 30, 35],
  pts: [10, 15, 25, 30],
  reb: [3, 5, 8, 10],
  ast: [2, 4, 6, 8],
  stl: [0, 1, 2, 3],
  blk: [0, 1, 2, 3],
  // Negated, because fewer turnovers are better.
  to: [-3, -2, -1, 0],
  tpm: [1, 2, 3, 5],
};

export function tone(stat: Stat, value: number) {
  const score = stat === "to" ? -value : value;
  return TONES[BOUNDS[stat].filter((bound) => score >= bound).length];
}

export function byWeek(games: LoggedGame[]) {
  return [...Map.groupBy(games, ({ week }) => week)].map(([week, games]) => {
    const scores = fantasyScores(games);
    return { week, games, best: scores.length ? Math.max(...scores) : null };
  });
}

export function form(games: LoggedGame[]) {
  const scores = fantasyScores(games);
  return {
    played: scores.length,
    total: games.length,
    season: average(scores),
    recent: average(scores.slice(0, 5)),
  };
}

function fantasyScores(games: LoggedGame[]): number[] {
  return games.flatMap(({ played }) => (played ? [played.fantasy] : []));
}

function average(scores: number[]): number | null {
  if (!scores.length) return null;
  return scores.reduce((sum, score) => sum + score, 0) / scores.length;
}

export function parseGameLog(value: unknown): GameLog {
  const data = row(value);
  if (data.status !== "game_log") throw new Error("Invalid game log");
  return {
    status: "game_log",
    player: text(data.player),
    games: list(data.games, (value) => {
      const game = row(value);
      return {
        date: day(game.date),
        week: number(game.week),
        opponent: text(game.opponent),
        away: boolean(game.away),
        played: nullable(game.played, (value) => {
          const line = row(value);
          return Object.fromEntries(
            STATS.map(([key]) => [key, number(line[key])]),
          ) as Record<Stat, number>;
        }),
      };
    }),
  };
}
