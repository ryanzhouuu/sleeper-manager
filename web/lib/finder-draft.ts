/** The search being set up, before any offers exist. */
import type { TradeSetup } from "./trade";

export const MAX_PICKS = 3;

export interface FinderDraft {
  /** The searching team; absent means the owner's own. */
  my_roster_id?: number;
  /** Null searches every other team. */
  their_roster_id: number | null;
  start_week: number;
  give: string[];
  get: string[];
  /** Whether the finder may add players to a side that already has picks. */
  expand_give: boolean;
  expand_get: boolean;
  /** Players of the searching team who are never traded or dropped. */
  protected: string[];
}

export function emptyFinder(setup: TradeSetup): FinderDraft {
  return {
    ...searcher(setup, setup.you ?? setup.me),
    their_roster_id: null,
    start_week: setup.week + 1,
    give: [],
    get: [],
    expand_give: false,
    expand_get: false,
    protected: [],
  };
}

export function searchingTeam(draft: FinderDraft, setup: TradeSetup): number {
  return draft.my_roster_id ?? setup.me;
}

function searcher(setup: TradeSetup, id: number) {
  return id === setup.me ? {} : { my_roster_id: id };
}

export function chooseSearcher(
  draft: FinderDraft,
  setup: TradeSetup,
  id: number,
): FinderDraft {
  const { their_roster_id, start_week, get, expand_get } = draft;
  const next = {
    ...searcher(setup, id),
    their_roster_id,
    start_week,
    give: [],
    get,
    expand_give: false,
    expand_get,
    protected: [],
  };
  return their_roster_id === id ? chooseOpponent(next, null) : next;
}

export function chooseOpponent(
  draft: FinderDraft,
  id: number | null,
): FinderDraft {
  return { ...draft, their_roster_id: id, get: [], expand_get: false };
}

/** Picking a protected player releases him, since the two choices conflict. */
export function togglePick(
  draft: FinderDraft,
  side: "give" | "get",
  player: string,
): FinderDraft {
  const picks = draft[side];
  if (!picks.includes(player) && picks.length >= MAX_PICKS) return draft;
  const next = toggled(picks, player);
  const expand = side === "give" ? "expand_give" : "expand_get";
  return {
    ...draft,
    [side]: next,
    [expand]: draft[expand] && next.length > 0,
    protected: draft.protected.filter((id) => id !== player),
  };
}

export function toggleProtected(
  draft: FinderDraft,
  player: string,
): FinderDraft {
  if (draft.give.includes(player)) return draft;
  return { ...draft, protected: toggled(draft.protected, player) };
}

function toggled(players: string[], player: string): string[] {
  return players.includes(player)
    ? players.filter((id) => id !== player)
    : [...players, player];
}

/** What stops this search, in the words of the button that would start it. */
export function findIssue(
  draft: FinderDraft,
  setup: TradeSetup,
): string | null {
  const { give, get, their_roster_id } = draft;
  const roster = (id: number | null) =>
    setup.teams.find((team) => team.roster_id === id)?.players;
  const mine = roster(searchingTeam(draft, setup));
  const theirs = roster(their_roster_id);
  if (setup.week >= setup.last_start_week)
    return "no week is left to start a trade";
  if (
    draft.start_week <= setup.week ||
    draft.start_week > setup.last_start_week
  )
    return "pick a later start week";
  if (
    !mine ||
    (their_roster_id !== null &&
      (!theirs || their_roster_id === searchingTeam(draft, setup)))
  )
    return "pick two different teams";
  if (give.length + get.length === 0) return "pick a player to send or receive";
  if (Math.max(give.length, get.length) > MAX_PICKS)
    return `pick at most ${MAX_PICKS} players a side`;
  if (get.length > 0 && !theirs) return "pick the team that has your target";
  if (give.some((id) => draft.protected.includes(id)))
    return "send only players you do not keep";
  const missing = (ids: string[], players: { id: string }[] = []) =>
    ids.some((id) => !players.some((player) => player.id === id));
  if (missing([...give, ...draft.protected], mine) || missing(get, theirs))
    return "Rosters changed. Remove the players who moved";
  return null;
}

export function canFind(draft: FinderDraft, setup: TradeSetup): boolean {
  return findIssue(draft, setup) === null;
}

/** Picks that left their team stay visible, so none disappears from a search unnoticed. */
export function movedPlayers(draft: FinderDraft, setup: TradeSetup): string[] {
  const rostered = (id: number | null) =>
    new Set(
      setup.teams
        .find((team) => team.roster_id === id)
        ?.players.map((player) => player.id),
    );
  const mine = rostered(searchingTeam(draft, setup));
  const theirs = rostered(draft.their_roster_id);
  return [
    ...[...draft.give, ...draft.protected].filter((id) => !mine.has(id)),
    ...draft.get.filter((id) => !theirs.has(id)),
  ];
}

export function withoutPlayers(
  draft: FinderDraft,
  players: string[],
): FinderDraft {
  const kept = (ids: string[]) => ids.filter((id) => !players.includes(id));
  const give = kept(draft.give);
  const get = kept(draft.get);
  return {
    ...draft,
    give,
    get,
    expand_give: draft.expand_give && give.length > 0,
    expand_get: draft.expand_get && get.length > 0,
    protected: kept(draft.protected),
  };
}

export function finderForm(draft: FinderDraft): URLSearchParams {
  const { my_roster_id, their_roster_id } = draft;
  return new URLSearchParams({
    mode: "finder",
    ...(my_roster_id === undefined
      ? {}
      : { my_roster_id: String(my_roster_id) }),
    ...(their_roster_id === null
      ? {}
      : { their_roster_id: String(their_roster_id) }),
    give: draft.give.join(),
    get: draft.get.join(),
    expand_give: String(draft.expand_give || draft.give.length === 0),
    expand_get: String(draft.expand_get || draft.get.length === 0),
    protected: draft.protected.join(),
    start_week: String(draft.start_week),
  });
}

export function sameSearch(a: FinderDraft, b: FinderDraft): boolean {
  const canonical = (draft: FinderDraft) =>
    finderForm({
      ...draft,
      give: draft.give.toSorted(),
      get: draft.get.toSorted(),
      protected: draft.protected.toSorted(),
    }).toString();
  return canonical(a) === canonical(b);
}

/** The two sides a search is about; other choices only narrow it. */
export function searchTeams(draft: FinderDraft): string {
  return `${draft.my_roster_id ?? "owner"}:${draft.their_roster_id ?? "any"}`;
}
