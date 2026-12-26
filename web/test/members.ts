/** The members document, as the Worker sends it. */
export const MEMBERS = {
  waiting: [
    {
      id: "w1",
      name: "Pat",
      email: "pat@example.com",
      team: "geeg",
      claimed_at: "2026-12-26T21:52:00+00:00",
    },
  ],
  joined: [
    {
      id: "c1",
      name: "Owner",
      email: "owner@example.com",
      team: "my team",
      commissioner: true,
      finder: true,
      last_active_at: "2026-12-26T21:52:00+00:00",
    },
    {
      id: "m1",
      name: "Sam",
      email: "sam@example.com",
      team: "free agency",
      commissioner: false,
      finder: false,
      last_active_at: null,
    },
    {
      id: "m2",
      name: "Lee",
      email: "lee@example.com",
      team: "klintman fc",
      commissioner: false,
      finder: true,
      last_active_at: "2026-12-25T21:52:00+00:00",
    },
  ],
  open: ["bigdeeber", "geeg"],
};
