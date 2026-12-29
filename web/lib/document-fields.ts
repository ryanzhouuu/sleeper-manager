/** Readers that accept a field of a Worker document or reject the whole document. */
export class InvalidDocument extends Error {}

export function member(value: unknown, allowed: readonly string[]): string {
  if (typeof value !== "string" || !allowed.includes(value)) {
    throw new InvalidDocument("member");
  }
  return value;
}

export function flag(value: unknown): boolean {
  if (typeof value !== "boolean") {
    throw new InvalidDocument("flag");
  }
  return value;
}

export function timezone(value: unknown): string {
  const name = string(value);
  try {
    new Intl.DateTimeFormat("en-US", { timeZone: name });
  } catch {
    throw new InvalidDocument("timezone");
  }
  return name;
}

export function instant(value: unknown): Date {
  const date = new Date(string(value));
  if (Number.isNaN(date.getTime())) {
    throw new InvalidDocument("instant");
  }
  return date;
}

export function record(value: unknown): Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new InvalidDocument("object");
  }
  return value as Record<string, unknown>;
}

export function array(value: unknown): unknown[] {
  if (!Array.isArray(value)) {
    throw new InvalidDocument("array");
  }
  return value;
}

export function string(value: unknown): string {
  if (typeof value !== "string") {
    throw new InvalidDocument("string");
  }
  return value;
}

export function integer(value: unknown): number {
  if (typeof value !== "number" || !Number.isInteger(value)) {
    throw new InvalidDocument("integer");
  }
  return value;
}

export function nullableString(value: unknown): string | null {
  return value === null || value === undefined ? null : string(value);
}

export function nullableInteger(value: unknown): number | null {
  return value === null || value === undefined ? null : integer(value);
}

export function probability(value: unknown): number | null {
  const parsed = nullableNumber(value);
  if (parsed !== null && (parsed < 0 || parsed > 1)) {
    throw new InvalidDocument("probability");
  }
  return parsed;
}

export function number(value: unknown): number {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    throw new InvalidDocument("number");
  }
  return value;
}

export function nullableNumber(value: unknown): number | null {
  return value === null || value === undefined ? null : number(value);
}

export function nullableInstant(value: unknown): Date | null {
  return value === null || value === undefined ? null : instant(value);
}
