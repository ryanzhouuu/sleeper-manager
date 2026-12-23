/** Changes to the offer being built, kept apart from the page that shows it. */
import type { Analysis, TradeDraft, TradeSetup } from "./trade";

export function emptyDraft(setup: TradeSetup): TradeDraft {
  const other = setup.teams.find((team) => team.roster_id !== setup.me);
  return {
    their_roster_id: other?.roster_id ?? setup.me,
    give: [],
    get: [],
    my_drops: [],
    their_drops: [],
    returns: {},
    start_week: Math.min(setup.week + 1, setup.last_start_week),
  };
}

function keepReturns(
  returns: TradeDraft["returns"],
  keep: (player: string) => boolean,
): TradeDraft["returns"] {
  return Object.fromEntries(
    Object.entries(returns).filter(([player]) => keep(player)),
  );
}

export function chooseTeam(draft: TradeDraft, rosterId: number): TradeDraft {
  const leaving = new Set([...draft.get, ...draft.their_drops]);
  return {
    ...draft,
    their_roster_id: rosterId,
    get: [],
    their_drops: [],
    returns: keepReturns(draft.returns, (player) => !leaving.has(player)),
  };
}

/** Named drops belonged to the previous players, so a changed offer starts without them. */
export function togglePlayer(
  draft: TradeDraft,
  side: "give" | "get",
  player: string,
): TradeDraft {
  const chosen = draft[side];
  return {
    ...draft,
    [side]: chosen.includes(player)
      ? chosen.filter((id) => id !== player)
      : [...chosen, player],
    my_drops: [],
    their_drops: [],
  };
}

/** After a roster reload, keep only players still on the team they were picked from. */
export function currentDraft(draft: TradeDraft, setup: TradeSetup): TradeDraft {
  const on = (rosterId: number) =>
    new Set(
      setup.teams
        .find((team) => team.roster_id === rosterId)
        ?.players.map(({ id }) => id),
    );
  const mine = on(setup.me);
  const theirs = on(draft.their_roster_id);
  return {
    ...draft,
    give: draft.give.filter((id) => mine.has(id)),
    my_drops: draft.my_drops.filter((id) => mine.has(id)),
    get: draft.get.filter((id) => theirs.has(id)),
    their_drops: draft.their_drops.filter((id) => theirs.has(id)),
    returns: keepReturns(draft.returns, (id) => mine.has(id) || theirs.has(id)),
  };
}

function comparable(draft: TradeDraft): string {
  return JSON.stringify([
    draft.their_roster_id,
    draft.give,
    draft.get,
    draft.my_drops,
    draft.their_drops,
    Object.entries(draft.returns).sort(),
    draft.start_week,
  ]);
}

/** The Worker may answer a repeat with an older saved analysis, so the newest is not enough. */
export function findAnalysis(
  analyses: Analysis[],
  draft: TradeDraft,
): Analysis | undefined {
  const wanted = comparable(draft);
  return analyses.find((analysis) => comparable(analysis.request) === wanted);
}

/** Match the model's precision and suppress negative zero. */
export function signed(points: number): string {
  const magnitude = Math.abs(points).toFixed(1);
  if (magnitude === "0.0") return magnitude;
  return (points > 0 ? "+" : "−") + magnitude;
}
