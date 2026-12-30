/** Keep containers inside the monthly memory that the $5 Workers plan includes. */

/** Reserved memory is what Cloudflare bills. Jobs peak near 220 MB without a daily save. */
export const CONTAINER_SIZE = { vcpu: 1, memoryMib: 512, diskMb: 2000 };

const INCLUDED_GIB_HOURS = 25;
/** The rest is kept for jobs people are waiting for. */
const WARM_SHARE = 0.8;
/** Covers any billing month, whichever day it starts. */
const WINDOW_DAYS = 31;
const DAY_MS = 24 * 60 * 60 * 1000;

const INCLUDED_SECONDS =
  (INCLUDED_GIB_HOURS * 3600 * 1024) / CONTAINER_SIZE.memoryMib;

export interface Uptime {
  /** When the container stops unless more work arrives. */
  runningUntil: number;
  /** Seconds by UTC date. */
  secondsByDay: Record<string, number>;
}

export const NO_UPTIME: Uptime = { runningUntil: 0, secondsByDay: {} };

/** Count the container as running from `start` to `end`, without repeating time already counted. */
export function addUptime(uptime: Uptime, start: number, end: number): Uptime {
  const added = Math.max(0, end - Math.max(start, uptime.runningUntil));
  const today = utcDate(start);
  const secondsByDay = Object.fromEntries(recentDays(uptime, start));
  secondsByDay[today] = (secondsByDay[today] ?? 0) + added / 1000;
  return { runningUntil: Math.max(uptime.runningUntil, end), secondsByDay };
}

export function recentSeconds(uptime: Uptime, now: number): number {
  return recentDays(uptime, now).reduce(
    (total, [, seconds]) => total + seconds,
    0,
  );
}

/** Whether every container's recent use leaves room to start one before it is needed. */
export function canWarm(usedSeconds: number): boolean {
  return usedSeconds < INCLUDED_SECONDS * WARM_SHARE;
}

function recentDays(uptime: Uptime, now: number): [string, number][] {
  const oldest = Date.parse(utcDate(now)) - WINDOW_DAYS * DAY_MS;
  return Object.entries(uptime.secondsByDay).filter(
    ([day]) => Date.parse(day) >= oldest,
  );
}

function utcDate(time: number): string {
  return new Date(time).toISOString().slice(0, 10);
}
