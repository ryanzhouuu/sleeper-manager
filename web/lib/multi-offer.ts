/** A player stays with the sending team in the editor until a destination is chosen. */
import type { Side } from "./league-trades";
import type { TradeDraft, TradeResult, TradeSetup, TradeTeam } from "./trade";

export interface MultiDraft extends Pick<
  TradeDraft,
  "returns" | "start_week" | "pending"
> {
  mode: "multi";
  sides: (Side & { drops: string[] })[];
}

export type Offer = TradeDraft | MultiDraft;

export interface TeamGrade extends Pick<
  TradeResult,
  "give" | "get" | "periods" | "estimates" | "verdict"
> {
  roster_id: number;
  name: string;
  changes: TradeResult["changes"]["mine"];
  simulations: NonNullable<TradeResult["simulations"]>;
}

export interface MultiResult extends Pick<
  TradeResult,
  | "schema"
  | "computed_at"
  | "data_from"
  | "start_week"
  | "warnings"
  | "assumptions"
  | "pending"
> {
  grades: TeamGrade[];
  player_values: NonNullable<TradeResult["player_values"]>;
}

/** Preserve both original packages when a two-team trade grows. */
export function addTeam(
  draft: Offer,
  setup: TradeSetup,
  id: number,
): MultiDraft {
  const sides =
    "sides" in draft
      ? draft.sides
      : [
          {
            roster_id: draft.my_roster_id ?? setup.me,
            give: draft.give,
            get: draft.get,
          },
          {
            roster_id: draft.their_roster_id,
            give: draft.get,
            get: draft.give,
          },
        ];
  return {
    mode: "multi",
    start_week: draft.start_week,
    returns: draft.returns,
    sides: [...sides, { roster_id: id, give: [], get: [] }].map((side) => ({
      ...side,
      drops: [],
    })),
  };
}

/** Removing a team clears its transfers without rerouting players to a different team. */
export function withoutTeam(
  sides: MultiDraft["sides"],
  id: number,
): MultiDraft["sides"] {
  const leaving = sides.find((s) => s.roster_id === id)!;
  return sides
    .filter((s) => s !== leaving)
    .map((s) => ({
      ...s,
      give: s.give.filter((p) => !leaving.get.includes(p)),
      get: s.get.filter((p) => !leaving.give.includes(p)),
      drops: [],
    }));
}

export function removeTeam(
  draft: MultiDraft,
  setup: TradeSetup,
  id: number,
): Offer {
  const sides = withoutTeam(draft.sides, id);
  const remaining = new Set(sides.map((s) => s.roster_id));
  const shared = {
    start_week: draft.start_week,
    returns: currentReturns(draft, setup, remaining),
  };
  if (sides.length > 2) return { ...shared, mode: "multi", sides };
  const [first, second] = sides;
  return {
    ...shared,
    ...(first.roster_id === setup.me ? {} : { my_roster_id: first.roster_id }),
    their_roster_id: second.roster_id,
    give: first.give.filter((p) => second.get.includes(p)),
    get: second.give.filter((p) => first.get.includes(p)),
    my_drops: [],
    their_drops: [],
  };
}

function currentReturns(
  draft: MultiDraft,
  setup: TradeSetup,
  ids: Set<number>,
) {
  const players = new Set(
    setup.teams
      .filter((t) => ids.has(t.roster_id))
      .flatMap((t) => t.players.map((p) => p.id)),
  );
  return Object.fromEntries(
    Object.entries(draft.returns).filter(([p]) => players.has(p)),
  );
}

/** A reload can invalidate both ends of a route. */
export function currentSides(
  before: MultiDraft["sides"],
  teams: TradeTeam[],
): MultiDraft["sides"] {
  const rosters = new Map(
    teams.map((t) => [t.roster_id, new Set(t.players.map((p) => p.id))]),
  );
  const sides = before.map((s) => {
    const onTeam = (id: string) => rosters.get(s.roster_id)?.has(id);
    return { ...s, give: s.give.filter(onTeam), drops: s.drops.filter(onTeam) };
  });
  const sent = new Set(sides.flatMap((s) => s.give));
  return sides.map((s) => ({
    ...s,
    get: s.get.filter((id) => sent.has(id)),
  }));
}

export function currentMulti(draft: MultiDraft, setup: TradeSetup): MultiDraft {
  const sides = currentSides(draft.sides, setup.teams);
  return {
    ...draft,
    sides,
    returns: currentReturns(
      draft,
      setup,
      new Set(sides.map((s) => s.roster_id)),
    ),
  };
}

/** A null sender removes a player. A null recipient leaves the destination open. */
export function routePlayer<T extends Pick<MultiDraft, "sides">>(
  draft: T,
  player: string,
  from: number | null,
  to: number | null,
): T {
  const update = (players: string[], include: boolean) =>
    include
      ? players.includes(player)
        ? players
        : [...players, player]
      : players.filter((id) => id !== player);
  return {
    ...draft,
    sides: draft.sides.map((s) => ({
      roster_id: s.roster_id,
      give: update(s.give, s.roster_id === from),
      get: update(s.get, s.roster_id === to),
      drops: [],
    })),
  };
}

/** Between two teams there is only one place he can go. */
export function sendPlayer<T extends Pick<MultiDraft, "sides">>(
  draft: T,
  player: string,
  from: number,
): T {
  const others = draft.sides.filter(({ roster_id }) => roster_id !== from);
  const to = others.length === 1 ? others[0].roster_id : null;
  return routePlayer(draft, player, from, to);
}

/** Shared by the editor and the server proxy so incomplete offers never render as grades. */
export function exchangeIssue(
  sides: MultiDraft["sides"],
  { teams = 3, oneWay = false } = {},
): string | null {
  const ids = new Set(sides.map((s) => s.roster_id));
  if (
    ids.size !== sides.length ||
    ids.size < teams ||
    [...ids].some((id) => !Number.isSafeInteger(id) || id < 1)
  )
    return "Choose different teams";
  const sent = sides.flatMap((s) => s.give);
  const received = sides.flatMap((s) => s.get);
  const named = [...sent, ...sides.flatMap((s) => s.drops)];
  if (
    new Set(named).size !== named.length ||
    named.some((id) => !id) ||
    sides.some((s) => s.give.some((id) => s.get.includes(id)))
  )
    return "Check player assignments";
  if (sides.some((s) => s.give.length > 8 || s.get.length > 8))
    return "Limit each team to 8 sent and 8 received";
  if (
    received.length !== sent.length ||
    new Set(received).size !== sent.length ||
    sent.some((id) => !received.includes(id))
  )
    return "Choose a destination for each player";
  if (oneWay && sides.some((s) => !s.give.length && !s.get.length))
    return "Each team must send or receive";
  if (!oneWay && sides.some((s) => !s.give.length || !s.get.length))
    return "Each team must send and receive";
  const connected = new Set([sides[0]]);
  for (const team of connected) {
    for (const other of sides) {
      if (
        team.give.some((p) => other.get.includes(p)) ||
        team.get.some((p) => other.give.includes(p))
      )
        connected.add(other);
    }
  }
  return connected.size === sides.length
    ? null
    : "Connect all teams in one trade";
}
