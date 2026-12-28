import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { emptyFinder, type FinderDraft } from "@/lib/finder-draft";
import { parseTradeSetup } from "@/lib/trade";
import fixture from "@/test/fixtures/trade-setup.json";
import { FinderForm } from "./finder-form";

const parsed = parseTradeSetup(fixture);
const [template] = parsed.teams[0].players;
const setup = {
  ...parsed,
  teams: parsed.teams.map((team) => ({
    ...team,
    players: [
      ...team.players,
      { ...template, id: `extra${team.roster_id}`, name: "Fourth Man" },
    ],
  })),
};

function render(
  changes: Partial<FinderDraft> = {},
  props: {
    searching?: boolean;
    week?: number;
    league?: typeof setup;
    limitUnavailable?: boolean;
  } = {},
): string {
  const league = {
    ...(props.league ?? setup),
    week: props.week ?? setup.week,
  };
  return renderToStaticMarkup(
    <FinderForm
      setup={league}
      draft={{ ...emptyFinder(league), ...changes }}
      message={null}
      searching={props.searching ?? false}
      limitUnavailable={props.limitUnavailable ?? false}
      onReport={vi.fn()}
      onReload={vi.fn()}
      onDraft={vi.fn()}
      onFind={vi.fn()}
    />,
  ).replaceAll("<!-- -->", "");
}

function find(html: string): string {
  return html.match(/<button[^>]*class="analyze"[^>]*>[^<]*/)![0];
}

function pick(html: string, name: string): string {
  return html
    .split("<button")
    .map((part) => part.split("</button>")[0])
    .find((part) => part.includes("aria-pressed") && part.includes(name))!;
}

describe("the search form", () => {
  it("starts from your team, any opponent and no players", () => {
    const html = render();

    expect(html).toContain("My Team (you)");
    expect(html).toContain("any team</option>");
    expect(html).toContain("Pick one team to choose the players you want");
    expect(find(html)).toContain("disabled");
    expect(find(html)).toContain("pick a player to send or receive");
  });

  it("searches once a player is picked on either side", () => {
    expect(find(render({ give: ["a"] }))).toMatch(
      /^(?!.*disabled).*find trades/,
    );
    expect(find(render({ their_roster_id: 3, get: ["x"] }))).toContain(
      "find trades",
    );
  });

  it("says what the finder may do with each side", () => {
    const html = render({ their_roster_id: 3, give: ["a"] });

    expect(html).toContain("the finder may add players<");
    expect(html).toContain("the finder picks this side");
    for (const fixed of [
      render({ give: ["a"], expand: false }),
      render({ give: ["a", "b", "c"] }),
    ]) {
      expect(fixed).toContain("only these players");
      expect(fixed).not.toContain("the finder may add players<");
    }
  });

  it("names changed settings and stays quiet otherwise", () => {
    const changed = render({ expand: false, favor_recent: true });

    expect(changed).toContain("favoring recent games · not adding players");
    expect(render()).not.toContain("favoring recent games");
  });

  it("says when the trade block setting cannot be used", () => {
    const text =
      "Sleeper’s trade block is unavailable, so this search isn’t limited to it.";

    expect(render({}, { limitUnavailable: true })).toContain(text);
    expect(render()).not.toContain(text);
  });

  it("stops at three players a side", () => {
    const full = render({ give: ["a", "b", "c"] });

    expect(pick(full, "Fourth Man")).toContain("disabled");
    expect(pick(full, "Luka")).not.toContain("disabled");
    expect(pick(render({ give: ["a", "b"] }), "Fourth Man")).not.toContain(
      "disabled",
    );
  });

  it("blocks untouchable players on both sides but lets a pick go", () => {
    const marked = structuredClone(setup);
    marked.teams[0].players[0].untouchable = true;
    marked.teams[1].players[0].untouchable = true;
    const html = render({ their_roster_id: 3 }, { league: marked });
    const picked = render({ give: ["a"] }, { league: marked });

    expect(pick(html, "Luka")).toContain("disabled");
    expect(pick(html, "Jaren")).toContain("disabled");
    expect(pick(html, "Bench Guard")).not.toContain("disabled");
    expect(html).not.toContain("players to keep");
    expect(pick(picked, "Luka")).not.toContain("disabled");
    expect(find(picked)).toMatch(
      /disabled.*untouchable players cannot be picked/,
    );
  });

  it("names a pick who changed teams instead of dropping him", () => {
    const html = render({ give: ["a", "x", "gone"] });

    expect(html).toContain(
      "Jaren Jackson Jr. and a player on no roster changed teams.",
    );
    expect(html).toContain("remove them</button>");
    expect(find(html)).toContain("disabled");
  });

  it("explains when no week is left", () => {
    const html = render({ give: ["a"] }, { week: setup.last_start_week });

    expect(find(html)).toContain("no week is left to start a trade");
    expect(find(html)).toContain("disabled");
  });

  it("runs one search at a time", () => {
    const button = find(render({ give: ["a"] }, { searching: true }));

    expect(button).toContain("searching…");
    expect(button).toContain("disabled");
  });
});
