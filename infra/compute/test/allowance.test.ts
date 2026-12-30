import { expect, test } from "vitest";
import {
  addUptime,
  canWarm,
  NO_UPTIME,
  recentSeconds,
  type Uptime,
} from "../src/allowance";

const at = (time: string) => Date.parse(time);
const NOON = at("2026-12-30T12:00:00Z");
const MINUTE = 60_000;
const DAY = 24 * 60 * MINUTE;
const HOUR_SECONDS = 3600;

test("a container counts from its start until it stops", () => {
  const uptime = addUptime(NO_UPTIME, NOON, NOON + MINUTE);

  expect(recentSeconds(uptime, NOON)).toBe(60);
});

test("work on a running container only counts the added time", () => {
  let uptime = addUptime(NO_UPTIME, NOON, NOON + MINUTE);
  uptime = addUptime(uptime, NOON + MINUTE / 2, NOON + 2 * MINUTE);

  expect(recentSeconds(uptime, NOON)).toBe(120);
});

test("work that ends before the container would stop adds nothing", () => {
  const first = addUptime(NO_UPTIME, NOON, NOON + 5 * MINUTE);

  const second = addUptime(first, NOON + MINUTE, NOON + 2 * MINUTE);

  expect(recentSeconds(second, NOON)).toBe(300);
  expect(second.runningUntil).toBe(NOON + 5 * MINUTE);
});

test("the time a container was stopped is not counted", () => {
  let uptime = addUptime(NO_UPTIME, NOON, NOON + MINUTE);
  uptime = addUptime(uptime, NOON + 60 * MINUTE, NOON + 61 * MINUTE);

  expect(recentSeconds(uptime, NOON)).toBe(120);
});

test("use from an earlier day counts for 31 days, then is dropped", () => {
  const uptime = addUptime(NO_UPTIME, NOON, NOON + MINUTE);

  expect(recentSeconds(uptime, NOON + 31 * DAY)).toBe(60);
  expect(recentSeconds(uptime, NOON + 32 * DAY)).toBe(0);

  const later = NOON + 40 * DAY;
  expect(
    Object.keys(addUptime(uptime, later, later + MINUTE).secondsByDay),
  ).toEqual(["2027-02-08"]);
});

test("adding use leaves the previous record alone", () => {
  const before: Uptime = { runningUntil: 0, secondsByDay: {} };

  addUptime(before, NOON, NOON + MINUTE);

  expect(before).toEqual({ runningUntil: 0, secondsByDay: {} });
});

test("containers start early until 80% of the included 50 hours is used", () => {
  expect(canWarm(39.9 * HOUR_SECONDS)).toBe(true);
  expect(canWarm(40 * HOUR_SECONDS)).toBe(false);
});
