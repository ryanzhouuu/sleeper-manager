import { expect, test, vi } from "vitest";
import {
  easternDate,
  jobInput,
  MAX_SAVE_BYTES,
  priceDaily,
  takeDailySave,
  type PricingStore,
  type SaveStore,
} from "../src/daily-save";

const NOW = new Date("2026-12-23T10:00:00Z");
const SAVE = JSON.stringify({
  format: 1,
  season: 2026,
  taken_on: "2026-12-23",
  data: "abc",
});

function fakeStore(savedOn: string | null = "2026-12-22") {
  const saves: string[][] = [];
  const store: SaveStore = {
    savedOn: async () => savedOn,
    save: async (takenOn, document) => {
      saves.push([takenOn, document]);
    },
  };
  return { saves, store };
}

const prints = (stdout: string, exitCode = 0) =>
  vi.fn(async () => ({ exitCode, stdout }));

test.each([null, "2026-12-22"])(
  "a day without a save takes one (last: %s)",
  async (savedOn) => {
    const { saves, store } = fakeStore(savedOn);

    await takeDailySave(store, prints(SAVE), NOW);

    expect(saves).toEqual([["2026-12-23", SAVE]]);
  },
);

test("the second try does nothing after a good save", async () => {
  const { saves, store } = fakeStore("2026-12-23");
  const run = prints(SAVE);

  await takeDailySave(store, run, NOW);

  expect(run).not.toHaveBeenCalled();
  expect(saves).toEqual([]);
});

test.each([
  ["a failing job", prints(SAVE, 1)],
  ["no output", prints("")],
  ["output that is not a save", prints('{"format": 1}')],
  [
    "an oversized save",
    prints(
      JSON.stringify({
        ...JSON.parse(SAVE),
        data: "a".repeat(MAX_SAVE_BYTES),
      }),
    ),
  ],
])("%s keeps the previous save", async (_, run) => {
  const { saves, store } = fakeStore();

  await expect(takeDailySave(store, run, NOW)).rejects.toThrow("Daily save");

  expect(saves).toEqual([]);
});

test("dates follow Eastern time", () => {
  expect(easternDate(new Date("2026-12-23T04:59:00Z"))).toBe("2026-12-22");
  expect(easternDate(new Date("2026-12-23T05:00:00Z"))).toBe("2026-12-23");
});

test("a save travels inside the request", () => {
  expect(JSON.parse(jobInput('{"schema": 1, "give": ["a"]}', SAVE))).toEqual({
    schema: 1,
    give: ["a"],
    snapshot: JSON.parse(SAVE),
  });
});

test.each([null, "{broken"])(
  "a request without a usable save is unchanged (%s)",
  (saved) => {
    expect(jobInput('{"schema": 1}', saved)).toBe('{"schema": 1}');
  },
);

test.each([true, false])(
  "pricing runs only what it queued (%s)",
  async (queued) => {
    const queueUnlessPriced = vi
      .fn<PricingStore["queueUnlessPriced"]>()
      .mockResolvedValue(queued);
    const analyze = vi.fn<(id: string) => Promise<void>>();

    await priceDaily({ queueUnlessPriced }, analyze, NOW);

    const [id, at] = queueUnlessPriced.mock.calls[0];
    expect(id).toMatch(/^[0-9a-f]{32}$/);
    expect(at).toBe(NOW.toISOString());
    expect(analyze.mock.calls).toEqual(queued ? [[id]] : []);
  },
);
