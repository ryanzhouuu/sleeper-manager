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

/** Lowest score of each tone, best first. */
const TONES = [
  ["elite", 50],
  ["great", 40],
  ["good", 30],
  ["fair", 20],
  ["poor", -Infinity],
] as const;

export function tone(points: number) {
  return TONES.find(([, least]) => points >= least)![0];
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
