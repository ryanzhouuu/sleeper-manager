/** People a page can be shown to. */
import type { Viewer } from "@/lib/viewer";

type SignedIn = Extract<Viewer, { signed_in: true }>;

export const member: SignedIn = {
  signed_in: true,
  name: "Sam",
  email: "sam@example.com",
  team: "free agency",
  role: "member",
  member_status: "approved",
  finder: false,
  csrf: "proof",
  waiting: null,
};

export const newcomer: SignedIn = {
  ...member,
  team: null,
  member_status: "new",
};

export const commissioner: SignedIn = {
  ...member,
  name: "Owner",
  email: "owner@example.com",
  team: "my team",
  role: "commissioner",
  finder: true,
  waiting: 2,
};
