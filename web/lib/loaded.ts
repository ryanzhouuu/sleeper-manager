/** What a browser read or write gives back: the expected document, or why not. */
import { explain, request } from "./control-client";
import { parseControlDocument } from "./control-document";

export type Loaded<T> =
  | { status: "ok"; data: T }
  /** `ended` means only signing in again can help; `refused`, that this account may not ask. */
  | { status: "error"; message: string; ended?: true; refused?: true };

export const UNREACHABLE = {
  status: "error",
  message: "Could not reach your league.",
} as const;

/** Anything other than the expected document is a refusal, a message or unusable. */
export function interpret<T>(
  value: unknown,
  status: string,
  parse: (value: unknown) => T,
): Loaded<T> {
  if ((value as { status?: unknown } | null)?.status === status)
    return { status: "ok", data: parse(value) };
  const document = parseControlDocument(value);
  if (document.status === "denied")
    return {
      status: "error",
      message: explain(document),
      ...(document.signed_in ? { refused: true } : { ended: true }),
    };
  if (document.status === "message")
    return { status: "error", message: explain(document) };
  return UNREACHABLE;
}

export async function load<T>(
  answer: () => Promise<unknown>,
  status: string,
  parse: (value: unknown) => T,
): Promise<Loaded<T>> {
  try {
    return interpret(await answer(), status, parse);
  } catch {
    return UNREACHABLE;
  }
}

export function read<T>(
  path: string,
  status: string,
  parse: (value: unknown) => T,
): Promise<Loaded<T>> {
  return load(() => request(path), status, parse);
}
