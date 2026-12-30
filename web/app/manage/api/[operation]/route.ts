/** Only known operations reach the Worker, and each read forwards only its own fields. */
import { forwardControl } from "@/lib/control-backend";
import type { ControlOperation } from "@/lib/control-types";

type Context = { params: Promise<{ operation: string }> };

const WRITES: readonly string[] = [
  "replan",
  "logout",
  "override",
  "trade",
  "claim",
  "members",
  "untouchables",
  "pending-trades",
] satisfies ControlOperation[];
const READS = {
  teams: [],
  members: [],
  analytics: ["range"],
  runs: ["member", "tool", "page"],
  run: ["id"],
} as const;

export async function GET(request: Request, { params }: Context) {
  const { operation } = await params;
  if (!isRead(operation)) return new Response(null, { status: 404 });
  const given = new URL(request.url).searchParams;
  const query = new URLSearchParams();
  for (const field of READS[operation]) {
    const value = given.get(field);
    if (value !== null) query.set(field, value);
  }
  return forwardControl(request, `/manage/${operation}`, query.toString());
}

export async function POST(request: Request, { params }: Context) {
  const { operation } = await params;
  if (!WRITES.includes(operation)) return new Response(null, { status: 404 });
  return forwardControl(request, `/manage/${operation as ControlOperation}`);
}

function isRead(operation: string): operation is keyof typeof READS {
  return Object.hasOwn(READS, operation);
}
