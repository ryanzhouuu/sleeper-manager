/** The search being set up, before any offers exist. */
import { savedSettings, type FinderSettings } from "./finder-settings";
import type { TradeSetup } from "./trade";

export const MAX_PICKS = 3;

export interface FinderDraft extends FinderSettings {
  /** The searching team; absent means the signed-in person's own. */
  my_roster_id?: number;
  /** Null searches every other team. */
  their_roster_id: number | null;
  start_week: number;
  give: string[];
  get: string[];
  /** Search the rosters that pending trades would leave. */
  pending: boolean;
}

export function emptyFinder(
  setup: TradeSetup,
  { expand, favor_recent, on_block_only }: FinderSettings = savedSettings(),
): FinderDraft {
  return {
    their_roster_id: null,
    start_week: setup.week + 1,
    give: [],
    get: [],
    expand,
    favor_recent,
    on_block_only,
    pending: false,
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
  const { their_roster_id, start_week, get } = draft;
  const { expand, favor_recent, on_block_only, pending } = draft;
  const next = {
    ...searcher(setup, id),
    their_roster_id,
    start_week,
    give: [],
    get,
    expand,
    favor_recent,
    on_block_only,
    pending,
  };
  return their_roster_id === id ? chooseOpponent(next, null) : next;
}

export function chooseOpponent(
  draft: FinderDraft,
  id: number | null,
): FinderDraft {
  return { ...draft, their_roster_id: id, get: [] };
}

export function togglePick(
  draft: FinderDraft,
  side: "give" | "get",
  player: string,
): FinderDraft {
  const picks = draft[side];
  if (!picks.includes(player) && picks.length >= MAX_PICKS) return draft;
  return {
    ...draft,
    [side]: picks.includes(player)
      ? picks.filter((id) => id !== player)
      : [...picks, player],
  };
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
  const missing = (ids: string[], players: { id: string }[] = []) =>
    ids.some((id) => !players.some((player) => player.id === id));
  if (missing(give, mine) || missing(get, theirs))
    return "Rosters changed. Remove the players who moved";
  if (
    [...mine, ...(theirs ?? [])].some(
      ({ id, untouchable }) =>
        untouchable && (give.includes(id) || get.includes(id)),
    )
  )
    return "untouchable players cannot be picked";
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
    ...draft.give.filter((id) => !mine.has(id)),
    ...draft.get.filter((id) => !theirs.has(id)),
  ];
}

export function withoutPlayers(
  draft: FinderDraft,
  players: string[],
): FinderDraft {
  const kept = (ids: string[]) => ids.filter((id) => !players.includes(id));
  return {
    ...draft,
    give: kept(draft.give),
    get: kept(draft.get),
  };
}

/** An empty side is always open, and a full one has no room whatever the setting. */
export function mayGrow(draft: FinderDraft, side: "give" | "get"): boolean {
  const { length } = draft[side];
  return length === 0 || (draft.expand && length < MAX_PICKS);
}

/** The search as it can run now; without Sleeper's trade block it cannot be limited to it. */
export function usableSearch(
  draft: FinderDraft,
  setup: TradeSetup,
): FinderDraft {
  return {
    ...draft,
    on_block_only: draft.on_block_only && setup.trade_block,
  };
}

/** Edits to a usable search keep the choice it had to leave out. */
export function rememberLimit(
  edited: FinderDraft,
  chosen: FinderDraft,
  setup: TradeSetup,
): FinderDraft {
  return setup.trade_block
    ? edited
    : { ...edited, on_block_only: chosen.on_block_only };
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
    expand_give: String(mayGrow(draft, "give")),
    expand_get: String(mayGrow(draft, "get")),
    favor_recent: String(draft.favor_recent),
    on_block_only: String(draft.on_block_only),
    start_week: String(draft.start_week),
    pending: String(draft.pending),
  });
}

export function sameSearch(a: FinderDraft, b: FinderDraft): boolean {
  const canonical = (draft: FinderDraft) =>
    finderForm({
      ...draft,
      give: draft.give.toSorted(),
      get: draft.get.toSorted(),
    }).toString();
  return canonical(a) === canonical(b);
}

/** The two sides a search is about; other choices only narrow it. */
export function searchTeams(draft: FinderDraft): string {
  return `${draft.my_roster_id ?? "mine"}:${draft.their_roster_id ?? "any"}`;
}
