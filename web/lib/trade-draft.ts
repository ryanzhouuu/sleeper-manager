/** Changes to the offer being built, kept apart from the page that shows it. */
import { currentMulti, type Offer } from "./multi-offer";
import type { Analysis, TradeDraft, TradeSetup } from "./trade";

/** Start from the visitor's team, or the owner's until one is picked. */
export function emptyDraft(setup: TradeSetup): TradeDraft {
  const first = setup.you ?? setup.me;
  const other = setup.teams.find((team) => team.roster_id !== first);
  const draft = {
    their_roster_id: other?.roster_id ?? first,
    give: [],
    get: [],
    my_drops: [],
    their_drops: [],
    returns: {},
    start_week: Math.min(setup.week + 1, setup.last_start_week),
  };
  return withFirstTeam(draft, setup, first);
}

/** A newly picked team moves to the left, unless players are already in the offer. */
export function draftForTeam(draft: Offer, setup: TradeSetup): Offer {
  if ("sides" in draft || draft.give.length + draft.get.length > 0)
    return draft;
  const next = { ...emptyDraft(setup), start_week: draft.start_week };
  return draft.their_roster_id === firstTeam(next, setup)
    ? next
    : { ...next, their_roster_id: draft.their_roster_id };
}

function keepReturns(
  returns: TradeDraft["returns"],
  keep: (player: string) => boolean,
): TradeDraft["returns"] {
  return Object.fromEntries(
    Object.entries(returns).filter(([player]) => keep(player)),
  );
}

/** The roster on the left, whose change the result reports. */
export function firstTeam(draft: TradeDraft, setup: TradeSetup): number {
  return draft.my_roster_id ?? setup.me;
}

/** The owner's own team is left out of the request, as in offers saved without one. */
function withFirstTeam(
  draft: TradeDraft,
  setup: TradeSetup,
  rosterId: number,
): TradeDraft {
  const next = { ...draft, my_roster_id: rosterId };
  if (rosterId === setup.me) delete (next as TradeDraft).my_roster_id;
  return next;
}

export function chooseFirstTeam(
  draft: TradeDraft,
  setup: TradeSetup,
  rosterId: number,
): TradeDraft {
  const leaving = new Set([...draft.give, ...draft.my_drops]);
  return {
    ...withFirstTeam(draft, setup, rosterId),
    give: [],
    my_drops: [],
    returns: keepReturns(draft.returns, (player) => !leaving.has(player)),
  };
}

export function chooseSecondTeam(
  draft: TradeDraft,
  rosterId: number,
): TradeDraft {
  const leaving = new Set([...draft.get, ...draft.their_drops]);
  return {
    ...draft,
    their_roster_id: rosterId,
    get: [],
    their_drops: [],
    returns: keepReturns(draft.returns, (player) => !leaving.has(player)),
  };
}

/** The same offer seen from the other team. */
export function swapTeams(draft: TradeDraft, setup: TradeSetup): TradeDraft {
  return {
    ...withFirstTeam(draft, setup, draft.their_roster_id),
    their_roster_id: firstTeam(draft, setup),
    give: draft.get,
    get: draft.give,
    my_drops: draft.their_drops,
    their_drops: draft.my_drops,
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
export function currentDraft(draft: Offer, setup: TradeSetup): Offer {
  if ("sides" in draft) return currentMulti(draft, setup);
  const on = (rosterId: number) =>
    new Set(
      setup.teams
        .find((team) => team.roster_id === rosterId)
        ?.players.map(({ id }) => id),
    );
  const mine = on(firstTeam(draft, setup));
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

function comparable(draft: Offer): string {
  if ("sides" in draft)
    return JSON.stringify([
      draft.sides.map((s) => [s.roster_id, s.give, s.get, s.drops]),
      Object.entries(draft.returns).sort(),
      draft.start_week,
    ]);
  return JSON.stringify([
    draft.my_roster_id ?? null,
    draft.their_roster_id,
    draft.give,
    draft.get,
    draft.my_drops,
    draft.their_drops,
    Object.entries(draft.returns).sort(),
    draft.start_week,
  ]);
}

/** Whether every player in the offer is still on the team that would send or drop him. */
export function isCurrent(draft: Offer, setup: TradeSetup): boolean {
  return comparable(currentDraft(draft, setup)) === comparable(draft);
}

/** The Worker may answer a repeat with an older saved analysis, so the newest is not enough. */
export function findAnalysis(
  analyses: Analysis[],
  draft: Offer,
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
