import { describe, expect, it } from "vitest";
import {
  calendarDayKey,
  formatLocalTime,
  formatPointsFor,
  formatRecord,
  formatScore,
  groupGamesByDay,
  openDayKey,
  opponentLabel,
  ranBy,
} from "./format";
import type { GameItem } from "./home";

function game(start: string, overrides: Partial<GameItem> = {}): GameItem {
  return {
    start: new Date(start),
    player_name: "Jalen Brunson",
    injury_status: null,
    player_image_url: null,
    opponent: "BOS",
    opponent_image_url: null,
    home: false,
    ...overrides,
  };
}

describe("groupGamesByDay", () => {
  it("groups by the league's calendar day and orders by start", () => {
    const late = game("2026-10-22T04:30:00Z", { player_name: "Late" });
    const early = game("2026-10-21T23:00:00Z", { player_name: "Early" });
    const next = game("2026-10-23T00:00:00Z", { player_name: "Next" });

    const days = groupGamesByDay([next, late, early], "America/Chicago");

    expect(days.map((day) => day.label)).toEqual(["Wed Oct 21", "Thu Oct 22"]);
    expect(days[0].games.map((g) => g.player_name)).toEqual(["Early", "Late"]);
    expect(days[1].games.map((g) => g.player_name)).toEqual(["Next"]);
  });

  it("uses the given timezone for day boundaries", () => {
    const days = groupGamesByDay([game("2026-10-22T04:30:00Z")], "UTC");

    expect(days[0].label).toBe("Thu Oct 22");
  });
});

describe("calendarDayKey", () => {
  it("names the calendar day in the given timezone", () => {
    const instant = new Date("2026-10-22T04:30:00Z");

    expect(calendarDayKey(instant, "America/Chicago")).toBe("2026-10-21");
    expect(calendarDayKey(instant, "UTC")).toBe("2026-10-22");
  });
});

describe("openDayKey", () => {
  const days = groupGamesByDay(
    [game("2026-10-21T23:00:00Z"), game("2026-10-23T23:00:00Z")],
    "America/Chicago",
  );

  it("opens today when today has games", () => {
    expect(openDayKey(days, "2026-10-21")).toBe("2026-10-21");
  });

  it("opens the next day with games when today has none", () => {
    expect(openDayKey(days, "2026-10-22")).toBe("2026-10-23");
    expect(openDayKey(days, "2026-10-19")).toBe("2026-10-21");
  });

  it("opens the last day once the week is over", () => {
    expect(openDayKey(days, "2026-10-25")).toBe("2026-10-23");
  });

  it("opens nothing without games", () => {
    expect(openDayKey([], "2026-10-21")).toBeNull();
  });
});

describe("formatLocalTime", () => {
  it("formats in the league timezone", () => {
    expect(
      formatLocalTime(new Date("2026-10-21T23:00:00Z"), "America/Chicago"),
    ).toBe("6:00 PM");
  });
});

describe("opponentLabel", () => {
  it.each([
    [false, "BOS", "@ BOS"],
    [true, "BOS", "vs BOS"],
    [false, null, "@ —"],
  ])("home=%s opponent=%s reads %s", (home, opponent, expected) => {
    expect(opponentLabel({ home, opponent })).toBe(expected);
  });
});

describe("formatScore", () => {
  it("shows one decimal", () => {
    expect(formatScore(142.6)).toBe("142.6");
    expect(formatScore(9)).toBe("9.0");
  });
});

describe("formatRecord", () => {
  it("shows ties only when nonzero", () => {
    expect(formatRecord({ wins: 2, losses: 1, ties: 0 })).toBe("2-1");
    expect(formatRecord({ wins: 2, losses: 1, ties: 1 })).toBe("2-1-1");
  });
});

describe("formatPointsFor", () => {
  it("labels season points", () => {
    expect(formatPointsFor(812.04)).toBe("812.0 pf");
  });
});

describe("who ran something", () => {
  const free = {
    name: "Free Agency",
    you: false,
    ran_at: "2026-12-26T21:52:00+00:00",
  };
  const mine = { name: "My Team", you: true, ran_at: "2026-12-26T22:05:00Z" };

  it("names a person and the moment", () => {
    expect(ranBy([free], "America/Chicago")).toBe(
      "Free Agency, Dec 26, 3:52 PM",
    );
    expect(ranBy([mine], "America/New_York")).toBe("you, Dec 26, 5:05 PM");
  });

  it("names everyone who shares a result, with the latest moment", () => {
    expect(ranBy([free, mine], "America/Chicago")).toBe(
      "Free Agency and you, Dec 26, 4:05 PM",
    );
  });
});
