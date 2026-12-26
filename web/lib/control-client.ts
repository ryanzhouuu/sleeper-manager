/** Browser writes stay on the app origin and carry the session's CSRF proof. */
import { parseControlDocument } from "./control-document";
import type {
  ControlDocument,
  ControlOperation,
  OverrideAction,
} from "./control-types";
import { parseViewer } from "./viewer";

export interface OverrideRequest {
  playerId: string;
  gameId: string;
  version: number;
  action: OverrideAction;
}

export type OverrideResult =
  { status: "saved" } | { status: "error"; message: string };

export const SESSION_ENDED = "Your session ended. Sign in again.";

/** What a refusal or message says to the person who asked. */
export function explain(document: ControlDocument): string {
  if (document.status === "denied")
    return document.signed_in ? "Your account cannot do this." : SESSION_ENDED;
  return document.status === "message"
    ? [document.title, document.message].filter(Boolean).join(". ")
    : "Could not save. Try again.";
}

export async function request(
  path: string,
  body?: URLSearchParams,
): Promise<unknown> {
  const response = await fetch(path, {
    method: body ? "POST" : "GET",
    body,
    cache: "no-store",
    credentials: "same-origin",
    signal: AbortSignal.timeout(25_000),
  });
  return response.json();
}

/** Send a form with the session's current proof, and return the answer unread. */
export async function postProven(
  operation: ControlOperation,
  fields: Record<string, string>,
): Promise<unknown> {
  const value = await request("/manage/api");
  if ((value as { status?: unknown } | null)?.status !== "viewer") return value;
  const viewer = parseViewer(value);
  if (!viewer.signed_in) return { status: "denied", signed_in: false };
  return request(
    `/manage/api/${operation}`,
    new URLSearchParams({ csrf: viewer.csrf, ...fields }),
  );
}

export async function submitOverride(
  answer: OverrideRequest,
): Promise<OverrideResult> {
  const result = parseControlDocument(
    await postProven("override", {
      player_id: answer.playerId,
      game_id: answer.gameId,
      version: String(answer.version),
      action: answer.action,
    }),
  );
  return result.status === "saved"
    ? { status: "saved" }
    : { status: "error", message: explain(result) };
}
