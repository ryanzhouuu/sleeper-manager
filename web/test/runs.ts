/** Saved runs opened from analytics, as the Worker sends them. */
import finderFixture from "./fixtures/trade-finder.json";
import tradesFixture from "./fixtures/trades.json";

const analysis = tradesFixture.analyses[1];
const by = [
  { name: "free agency", you: false, ran_at: "2026-12-26T21:52:00+00:00" },
];

export const OPENED_OFFER = {
  status: "run",
  tool: "offer",
  by,
  analysis: { ...analysis, request: { ...analysis.request, my_roster_id: 6 } },
};

export const OPENED_SEARCH = {
  status: "run",
  tool: "search",
  by,
  search: {
    ...finderFixture,
    request: {
      schema: 1,
      mode: "finder",
      my_roster_id: 3,
      their_roster_id: null,
      start_week: 11,
      give: ["a"],
      get: [] as string[],
      expand_give: true,
      expand_get: true,
      protected: ["b"],
      off_limits: ["x"],
      favor_recent: true,
    },
  },
};
