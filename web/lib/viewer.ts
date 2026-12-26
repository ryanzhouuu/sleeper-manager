/** Who is looking, and which pages they can open. The Worker enforces the same rules. */
export const PAGES = [
  "/trade",
  "/dashboard",
  "/members",
  "/analytics",
] as const;
export type Page = (typeof PAGES)[number];

const ROLES = ["member", "commissioner"] as const;
const STATUSES = ["new", "pending", "approved", "declined", "removed"] as const;

export type Viewer =
  | { signed_in: false }
  | {
      signed_in: true;
      name: string;
      email: string;
      /** The claimed team, which may still be waiting or declined. */
      team: string | null;
      role: (typeof ROLES)[number];
      member_status: (typeof STATUSES)[number];
      finder: boolean;
      csrf: string;
      /** Claims to review; only the commissioner gets a number. */
      waiting: number | null;
    };

export function canOpen(viewer: Viewer, page: Page): boolean {
  if (!viewer.signed_in || viewer.member_status !== "approved") return false;
  return page === "/trade" || viewer.role === "commissioner";
}

export function parseViewer(value: unknown): Viewer {
  const row = value as Record<string, unknown> | null;
  if (!row || typeof row !== "object" || row.status !== "viewer")
    throw new Error("Invalid viewer");
  if (row.signed_in === false) return { signed_in: false };
  const { signed_in, name, email, team, finder, csrf, waiting } = row;
  const role = ROLES.find((known) => known === row.role);
  const status = STATUSES.find((known) => known === row.member_status);
  if (
    signed_in !== true ||
    typeof name !== "string" ||
    typeof email !== "string" ||
    (team !== null && typeof team !== "string") ||
    role === undefined ||
    status === undefined ||
    typeof finder !== "boolean" ||
    typeof csrf !== "string" ||
    (waiting !== null && !Number.isInteger(waiting))
  )
    throw new Error("Invalid viewer");
  return {
    signed_in,
    name,
    email,
    team,
    role,
    member_status: status,
    finder,
    csrf,
    waiting: waiting as number | null,
  };
}
