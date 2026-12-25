/** Browse one deal at a time, with its variations behind the best visible version. */
import type { FinderOffer, Fit } from "./trade-finder";

export type FitFilter = Fit | "all";

export function groupOffers<T extends { group: string; fit: Fit }>(
  offers: T[],
  filter: FitFilter,
): T[][] {
  const found = new Map<string, T[]>();
  for (const offer of offers) {
    if (filter !== "all" && offer.fit !== filter) continue;
    const members = found.get(offer.group) ?? [];
    members.push(offer);
    found.set(offer.group, members);
  }
  return Array.from(found.values());
}

export function groupCounts(
  offers: { group: string; fit: Fit }[],
): Record<FitFilter, number> {
  const count = (filter: FitFilter) => groupOffers(offers, filter).length;
  return {
    all: count("all"),
    strong: count("strong"),
    good: count("good"),
    possible: count("possible"),
  };
}

/** Which offer is on screen; the group finds its deal again when a filter hides it. */
export interface Choice {
  group: string;
  key: string;
}

export function choiceOf({ group, draft }: FinderOffer): Choice {
  const { their_roster_id, give, get } = draft;
  return { group, key: JSON.stringify([their_roster_id, give, get]) };
}

/** Return to the chosen offer, its deal's visible leader, or the first deal. */
export function locate(
  groups: FinderOffer[][],
  chosen: Choice | null,
): { group: number; version: number } | null {
  if (groups.length === 0) return null;
  const group = groups.findIndex(([leader]) => leader.group === chosen?.group);
  if (group < 0) return { group: 0, version: 0 };
  const version = groups[group].findIndex(
    (offer) => choiceOf(offer).key === chosen?.key,
  );
  return { group, version: Math.max(version, 0) };
}
