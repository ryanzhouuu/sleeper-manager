/** The sample league with trades in review: b for x in week 11, then y to my team in week 13. */
import setupFixture from "./fixtures/trade-setup.json";

type Player = (typeof setupFixture)["teams"][number]["players"][number];

const [mine, theirs] = setupFixture.teams;
const everyone = [...mine.players, ...theirs.players];
const named = (id: string): Player => everyone.find((p) => p.id === id)!;
const team = (from: typeof mine, ids: string[]) => ({
  ...from,
  players: ids.map(named),
});

export const SWAP = {
  id: "swap",
  week: 11,
  sides: [
    { roster_id: 6, give: ["b"], get: ["x"], drops: [] as string[] },
    { roster_id: 3, give: ["x"], get: ["b"], drops: [] as string[] },
  ],
  names: { b: "Bench Guard", x: "Jaren Jackson Jr." } as Record<string, string>,
};

export const LATER = {
  id: "later",
  week: 13,
  sides: [
    { roster_id: 3, give: ["y"], get: [] as string[], drops: [] as string[] },
    { roster_id: 6, give: [] as string[], get: ["y"], drops: ["c"] },
  ],
  names: { y: "No Estimate", c: "Injured Reserve" } as Record<string, string>,
};

const rosters = [
  { week: 11, teams: [team(mine, ["a", "x", "c"]), team(theirs, ["y", "b"])] },
  { week: 13, teams: [team(mine, ["a", "x", "y"]), team(theirs, ["b"])] },
];

export const PENDING_SETUP = {
  ...setupFixture,
  pending: { trades: [SWAP, LATER], rosters },
};

export const COMMISSIONER_SETUP = {
  ...setupFixture,
  pending: {
    ...PENDING_SETUP.pending,
    entries: [SWAP, LATER].map((trade, index) => ({
      ...trade,
      entered_at: `2026-12-30T0${index}:00:00+00:00`,
      problem: null as string | null,
    })),
    active_limit: 3,
  },
};

/** A trade as saved requests hold it, without the names. */
export const SAVED_SWAP = {
  id: SWAP.id,
  week: SWAP.week,
  entered_week: 10,
  entered_at: "2026-12-30T00:00:00+00:00",
  sides: SWAP.sides,
};
