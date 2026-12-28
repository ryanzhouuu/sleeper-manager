/** How the finder searches, whoever is traded; remembered in this browser only. */

export interface FinderSettings {
  /** Whether the finder may add players around the ones picked on either side. */
  expand: boolean;
  favor_recent: boolean;
  /** Whether players the finder adds to the side received must be on the trade block. */
  on_block_only: boolean;
}

export const SETTINGS_KEY = "trade-finder-settings";
export const DEFAULT_SETTINGS: FinderSettings = {
  expand: true,
  favor_recent: false,
  on_block_only: false,
};

/** Storage can be blocked, which only means the settings last until the page closes. */
export function saveSettings(change: Partial<FinderSettings>): void {
  try {
    localStorage.setItem(
      SETTINGS_KEY,
      JSON.stringify({ ...savedSettings(), ...change }),
    );
  } catch {
    return;
  }
}

/** A setting that is missing or unreadable keeps its default. */
export function savedSettings(): FinderSettings {
  try {
    const saved: unknown = JSON.parse(
      localStorage.getItem(SETTINGS_KEY) ?? "null",
    );
    const settings = (saved ?? {}) as Record<string, unknown>;
    const read = (name: keyof FinderSettings) => {
      const value = settings[name];
      return typeof value === "boolean" ? value : DEFAULT_SETTINGS[name];
    };
    return {
      expand: read("expand"),
      favor_recent: read("favor_recent"),
      on_block_only: read("on_block_only"),
    };
  } catch {
    return DEFAULT_SETTINGS;
  }
}

/** Only what differs from the defaults, so a remembered change is never a surprise. */
export function changedSettings(settings: FinderSettings): string[] {
  return [
    ...(settings.favor_recent ? ["favoring recent games"] : []),
    ...(settings.expand ? [] : ["not adding players"]),
    ...(settings.on_block_only ? ["only trade block players"] : []),
  ];
}
