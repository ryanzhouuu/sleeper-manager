/** Order a roster by name or by value above the best projected free agent. */
import { packageValue, type Report } from "./league-trades";
import type { TradePlayer, TradeSetup } from "./trade";

export const SORTS = {
  value_desc: "highest value",
  value_asc: "lowest value",
  name_asc: "name a–z",
  name_desc: "name z–a",
} as const;
export type Sort = keyof typeof SORTS;

const VALUES_LAST_MS = 12 * 60 * 60 * 1000;

/** Players without a value stay last in either direction, in roster order. */
export function sortPlayers(
  players: TradePlayer[],
  sort: Sort,
  report: Report | undefined,
): TradePlayer[] {
  const direction = sort.endsWith("_desc") ? -1 : 1;
  if (sort.startsWith("name"))
    return players.toSorted(
      (a, b) => direction * a.name.localeCompare(b.name, "en"),
    );
  if (!report) return players;
  const values = new Map(
    players.map(({ id }) => [id, packageValue([id], report)]),
  );
  return players.toSorted((a, b) => {
    const [first, second] = [values.get(a.id)!, values.get(b.id)!];
    if (first === null || second === null)
      return Number(first === null) - Number(second === null);
    return direction * (first - second);
  });
}

/** Values move slowly, so the builder only asks again after half a day or a roster move. */
export function needsValues(setup: TradeSetup, now: number): boolean {
  const saved = setup.league_report;
  return (
    !saved ||
    now - Date.parse(saved.saved_at) > VALUES_LAST_MS ||
    setup.teams.some((team) =>
      team.players.some(({ id }) => !(id in saved.result.weekly_points)),
    )
  );
}
