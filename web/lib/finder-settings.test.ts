import { afterEach, describe, expect, it, vi } from "vitest";
import {
  changedSettings,
  DEFAULT_SETTINGS,
  savedSettings,
  saveSettings,
  SETTINGS_KEY,
} from "./finder-settings";

function store(initial: string | null) {
  const items = new Map(initial === null ? [] : [[SETTINGS_KEY, initial]]);
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => items.get(key) ?? null,
    setItem: (key: string, value: string) => items.set(key, value),
  });
}

afterEach(() => vi.unstubAllGlobals());

describe("finder settings", () => {
  it("adds players and treats every game alike until told otherwise", () => {
    store(null);

    expect(savedSettings()).toEqual({
      expand: true,
      favor_recent: false,
      on_block_only: false,
    });
  });

  it("remembers each change without touching the others", () => {
    store(null);
    saveSettings({ on_block_only: true });
    saveSettings({ expand: false });

    expect(savedSettings()).toEqual({
      expand: false,
      favor_recent: false,
      on_block_only: true,
    });
  });

  it.each(["not json", "3", "[]", '{"expand":"no"}', "null"])(
    "falls back to the defaults for %s",
    (saved) => {
      store(saved);

      expect(savedSettings()).toEqual(DEFAULT_SETTINGS);
    },
  );

  it("keeps the readable half of a partly unreadable save", () => {
    store('{"favor_recent":true,"expand":1}');

    expect(savedSettings()).toEqual({
      expand: true,
      favor_recent: true,
      on_block_only: false,
    });
  });

  it("works while storage is blocked", () => {
    vi.stubGlobal("localStorage", {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("blocked");
      },
    });

    expect(() => saveSettings(DEFAULT_SETTINGS)).not.toThrow();
    expect(savedSettings()).toEqual(DEFAULT_SETTINGS);
  });

  it("names only what differs from the defaults", () => {
    expect(changedSettings(DEFAULT_SETTINGS)).toEqual([]);
    expect(
      changedSettings({
        expand: false,
        favor_recent: true,
        on_block_only: true,
      }),
    ).toEqual([
      "favoring recent games",
      "not adding players",
      "only trade block players",
    ]);
  });
});
