/** Changes to the offer being built, kept apart from the page that shows it. */
import { currentMulti, type Offer } from "./multi-offer";
import { sameTrades, type PendingRef } from "./pending";
import type { Analysis, TradeDraft, TradeSetup } from "./trade";

/** Start from the signed-in person's team against the first other one. */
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

/** The roster on the left, whose change the result reports. */
export function firstTeam(draft: TradeDraft, setup: TradeSetup): number {
  return draft.my_roster_id ?? setup.me;
}

/** The signed-in person's team is left out of the request, and the Worker fills it in. */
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

function comparable(draft: Offer, setup: TradeSetup): string {
  if ("sides" in draft)
    return JSON.stringify([
      draft.sides.map((s) => [s.roster_id, s.give, s.get, s.drops]),
      Object.entries(draft.returns).sort(),
      draft.start_week,
    ]);
  return JSON.stringify([
    firstTeam(draft, setup),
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
  return (
    comparable(currentDraft(draft, setup), setup) === comparable(draft, setup)
  );
}

/** The Worker may answer a repeat with an older saved analysis, so the newest is not enough. */
export function findAnalysis(
  analyses: Analysis[],
  draft: Offer,
  setup: TradeSetup,
  counted: PendingRef[],
): Analysis | undefined {
  return sameOffers(analyses, draft, setup).find(({ request }) =>
    sameTrades(request.pending ?? [], counted),
  );
}

/** Analyses of the same offer, whichever pending trades they counted. */
export function sameOffers(
  analyses: Analysis[],
  draft: Offer,
  setup: TradeSetup,
): Analysis[] {
  const wanted = comparable(draft, setup);
  return analyses.filter(
    ({ request }) => comparable(request, setup) === wanted,
  );
}

/** Match the model's precision and suppress negative zero. */
export function signed(points: number): string {
  const magnitude = Math.abs(points).toFixed(1);
  if (magnitude === "0.0") return magnitude;
  return (points > 0 ? "+" : "−") + magnitude;
}
