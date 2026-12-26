/** Validate the short answers the Worker gives to any request. */
import type { ControlDocument } from "./control-types";

function record(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value))
    throw new Error("Invalid document");
  return value as Record<string, unknown>;
}

function text(value: unknown): string {
  if (typeof value !== "string") throw new Error("Invalid text");
  return value;
}

function boolean(value: unknown): boolean {
  if (typeof value !== "boolean") throw new Error("Invalid flag");
  return value;
}

export function parseControlDocument(value: unknown): ControlDocument {
  const row = record(value);
  switch (row.status) {
    case "saved":
      return { status: "saved" };
    case "login":
      return { status: "login", rejected: boolean(row.rejected) };
    case "message":
      return {
        status: "message",
        title: text(row.title),
        ...(row.message === undefined ? {} : { message: text(row.message) }),
      };
    case "denied":
      return { status: "denied", signed_in: boolean(row.signed_in) };
    default:
      throw new Error("Unknown document");
  }
}
