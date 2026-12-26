/** How the finder searches, whoever is traded; remembered in this browser only. */

export interface FinderSettings {
  /** Whether the finder may add players around the ones picked on either side. */
  expand: boolean;
  favor_recent: boolean;
}

export const SETTINGS_KEY = "trade-finder-settings";
export const DEFAULT_SETTINGS: FinderSettings = {
  expand: true,
  favor_recent: false,
};

/** Storage can be blocked, which only means the settings last until the page closes. */
export function saveSettings({ expand, favor_recent }: FinderSettings): void {
  try {
    localStorage.setItem(
      SETTINGS_KEY,
      JSON.stringify({ expand, favor_recent }),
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
    const { expand, favor_recent } = (saved ?? {}) as Record<string, unknown>;
    return {
      expand: typeof expand === "boolean" ? expand : DEFAULT_SETTINGS.expand,
      favor_recent:
        typeof favor_recent === "boolean"
          ? favor_recent
          : DEFAULT_SETTINGS.favor_recent,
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
  ];
}
