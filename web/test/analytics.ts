/** Analytics documents, as the Worker sends them. */
export const SUMMARY = {
  range: "week" as const,
  timezone: "America/Chicago",
  offers: 5,
  searches: 2,
  failed: 1,
  compute_seconds: 420,
  value_seconds: 45,
  people: [
    {
      id: "m1",
      name: "free agency",
      offers: 3,
      offer_seconds: 90,
      searches: 0,
      search_seconds: 0,
    },
    {
      id: "m2",
      name: "klintman fc",
      offers: 2,
      offer_seconds: 30,
      searches: 2,
      search_seconds: 255,
    },
  ],
  waits: [
    {
      tool: "offer" as const,
      typical_seconds: 28,
      longest_seconds: 72,
      failed: 0,
    },
    {
      tool: "search" as const,
      typical_seconds: null,
      longest_seconds: null,
      failed: 1,
    },
  ],
  failures: [
    {
      name: "klintman fc",
      tool: "search" as const,
      ran_at: "2026-12-26T03:02:00+00:00",
      reason: "timed_out",
      teams: 2,
      give: [],
      get: [{ id: "2441", name: "Walker Kessler" }],
    },
  ],
  wanted: [
    { id: "2304", name: "Franz Wagner", people: 3, times: 8 },
    { id: "2441", name: "Walker Kessler", people: 1, times: 1 },
  ],
};

const RUN = {
  id: "a".repeat(32),
  name: "free agency",
  you: false,
  tool: "offer" as const,
  ran_at: "2026-12-26T21:52:00+00:00",
  state: "done" as const,
  error: null,
  teams: 2,
  give: [{ id: "1", name: "Alex Sarr" }],
  get: [{ id: "2", name: "Franz Wagner" }],
  outcome: { change: 4.1 },
};

export const RUNS = {
  runs: [
    RUN,
    {
      ...RUN,
      id: "b".repeat(32),
      name: "my team",
      you: true,
      tool: "search" as const,
      give: [],
      get: [{ id: "2441", name: "Walker Kessler" }],
      outcome: { deals: 6 },
    },
  ],
  people: [
    { id: "m1", name: "free agency" },
    { id: "m2", name: "klintman fc" },
  ],
  more: true,
};
