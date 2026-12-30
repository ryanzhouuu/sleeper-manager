import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { emptyFinder } from "@/lib/finder-draft";
import { choiceOf } from "@/lib/finder-groups";
import { EMPTY_SESSION, type FinderSession } from "@/lib/finder-session";
import { parseTradeSetup } from "@/lib/trade";
import {
  parseFinder,
  type FinderOffer,
  type FinderResult,
} from "@/lib/trade-finder";
import finderFixture from "@/test/fixtures/trade-finder.json";
import setupFixture from "@/test/fixtures/trade-setup.json";
import { LATER, SWAP } from "@/test/pending";
import { FinderResults } from "./finder-results";

const job = parseFinder(finderFixture);
const result = job.result as FinderResult;
const [template] = parseTradeSetup(setupFixture).teams[0].players;
const setup = {
  ...parseTradeSetup(setupFixture),
  teams: [
    [6, "a", "b", "c", "d"] as const,
    [3, "w", "x", "y", "z"] as const,
    [7, "p", "q", "r", "s"] as const,
  ].map(([roster_id, ...ids]) => ({
    roster_id,
    name: `Team ${roster_id}`,
    players: ids.map((id) => ({ ...template, id, name: `Player ${id}` })),
  })),
};
const searched = { ...emptyFinder(setup), give: ["a"] };
const done: FinderSession = {
  ...EMPTY_SESSION,
  draft: searched,
  searched,
  job,
};

function render(changes: Partial<FinderSession> = {}, league = setup): string {
  return renderToStaticMarkup(
    <FinderResults
      setup={league}
      session={{ ...done, ...changes }}
      onFilter={vi.fn()}
      onChoose={vi.fn()}
      onEdit={vi.fn()}
      onFind={vi.fn()}
      onReload={vi.fn()}
    />,
  ).replaceAll("<!-- -->", "");
}

function finished(changes: Partial<FinderResult>): Partial<FinderSession> {
  return { job: { ...job, result: { ...result, ...changes } } };
}

/** The leader of the first deal becomes merely good, so a filter hides it. */
const mixed = finished({
  offers: result.offers.map((offer, index): FinderOffer =>
    index === 0 ? { ...offer, fit: "good" } : offer,
  ),
});

describe("before and during a search", () => {
  it("says what a search will do", () => {
    const html = render({ job: null, searched: null });

    expect(html).toContain("find trades");
    expect(html).not.toContain("offer 1");
  });

  it("shows progress instead of the previous offers", () => {
    const html = render({ starting: searched });

    expect(html).toContain('role="progressbar"');
    expect(html).not.toContain("Player w");
  });
});

describe("browsing offers", () => {
  it("counts deals under each fit and disables an empty one", () => {
    const html = render(mixed);
    const strongOnly = render();

    expect(html).toMatch(/aria-pressed="true"[^>]*>All 3</);
    expect(html).toMatch(/>Strong fit 3</);
    expect(html).toMatch(/>Good fit 1</);
    expect(strongOnly).toMatch(/disabled=""[^>]*>Good fit 0</);
    expect(html).not.toContain("Possible fit");
  });

  it("separates deals, versions, offers and simulations", () => {
    const html = render();

    expect(html).toContain("deal 1 of 3");
    expect(html).toContain("version 1 of 3");
    expect(html).toContain(
      "8 offers fit out of 8 simulated and 196 possible packages.",
    );
  });

  it("shows what each team gets, its change and its verdict", () => {
    const html = render();
    const [mine, theirs] = html.split("Team 3 gets");

    expect(mine).toContain("you get");
    expect(mine).toContain("Player w");
    expect(mine).toContain('<span class="delta" data-sign="1">+7.0</span>');
    expect(mine).toContain("helps");
    expect(theirs).toContain("Player a");
    expect(html).toContain("value gap 13.0%");
  });

  it("marks untouchable players in the packages", () => {
    const marked = structuredClone(setup);
    marked.teams[1].players[0].untouchable = true;
    const card = (html: string) =>
      html
        .match(/<li class="player-value">.*?<\/li>/gs)!
        .find((item) => item.includes("Player w"))!;

    expect(card(render({}, marked))).toContain('data-cue="untouchable"');
    expect(render()).not.toContain("data-cue");
  });

  it("replaces a leader the filter hides with his deal's next version", () => {
    const html = render({ ...mixed, filter: "strong" });

    expect(html).toContain("deal 1 of 3");
    expect(html).toContain("version 1 of 2");
    expect(html).toContain("Player d");
  });

  it("returns to the chosen version", () => {
    const html = render({ choice: choiceOf(result.offers[4]) });

    expect(html).toContain("deal 2 of 3");
    expect(html).toContain("version 2 of 3");
  });

  it("names every pickup and drop beside its team", () => {
    const [offer] = structuredClone(result.offers);
    offer.grades[1].changes = {
      dropped: [{ id: "z9", name: "Cut Center" }],
      added: [{ id: "z8", name: "New Guard" }],
    };
    const html = render(finished({ offers: [offer] }));

    expect(html).toContain("Team 3 drops: Cut Center");
    expect(html).toContain("Team 3 adds: New Guard");
    expect(html).not.toContain("version 1");
  });

  it("lists everyone who could move to IR and picks nobody", () => {
    const [offer] = structuredClone(result.offers);
    const options = ["Kyrie", "Luka", "Darryn"].map((name) => ({
      id: name,
      name,
    }));
    offer.grades[0].changes.reserve = { count: 1, options };
    offer.grades[1].changes.reserve = {
      count: 1,
      options: options.slice(0, 1),
    };
    const html = render(finished({ offers: [offer] }));

    expect(html).toContain("you move one of Kyrie, Luka, or Darryn to IR");
    expect(html).toContain("Team 3 moves Kyrie to IR");
    expect(render()).not.toContain("to IR");
  });

  it("holds both full grades without another request", () => {
    const html = render();
    const details = html.slice(html.indexOf("full analysis"));

    expect(details.match(/weekly change by period/g)).toHaveLength(2);
    expect(details.match(/better in 100%/g)).toHaveLength(2);
    expect(details).toContain("forecast estimate");
    expect(details).toContain("Games through Dec 22.");
  });

  it("offers the exact package for editing", () => {
    const html = render();

    expect(html).toContain("edit this offer</button>");
    expect(html).toContain("Nothing is shared until you analyze it.");
  });
});

describe("results that favor recent games", () => {
  const recent = { ...searched, favor_recent: true };

  it("follow the search that ran, not the switch", () => {
    const html = render({ searched: recent });

    expect(html).toContain("Favoring recent games in every projection");
    expect(html).toContain("The builder does not favor recent games");
    expect(html).toContain("These offers are for an earlier search");
    expect(render({ draft: recent })).not.toContain("Favoring recent games");
    expect(render({ draft: recent })).not.toContain("The builder does not");
  });
});

describe("results that used pending trades", () => {
  it("say so and name everyone, whatever the rosters show now", () => {
    const html = render(finished({ pending: [SWAP, LATER] }));

    expect(html).toContain("assumes 2 pending trades");
    expect(html).toContain("Bench Guard");
    expect(html).toContain("processes week 13");
    expect(render()).not.toContain("pending trade");
  });

  it("are for an earlier search once the switch changes", () => {
    expect(render({ draft: { ...searched, pending: true } })).toContain(
      "These offers are for an earlier search.",
    );
  });
});

describe("results that need care", () => {
  it("never claims that no trade exists", () => {
    const html = render(finished({ offers: [], verified: 5 }));

    expect(html).toContain("None of the 5 simulated offers fit.");
    expect(html).toContain("can miss a good trade");
    expect(render(finished({ offers: [], verified: 1 }))).toContain(
      "The one simulated offer did not fit.",
    );
  });

  it("explains a search that found nothing worth simulating", () => {
    const html = render(finished({ offers: [], verified: 0, screened: 4000 }));

    expect(html).toContain(
      "None of the 4,000 possible packages came close enough",
    );
  });

  it("says when the choices leave nothing to trade", () => {
    const html = render(finished({ offers: [], verified: 0, screened: 0 }));

    expect(html).toContain("These choices leave no package to try.");
    expect(html).not.toContain("None of the 0");
  });

  it("shows warnings about skipped players", () => {
    const html = render(
      finished({ offers: [], warnings: ["Bench Guard has no value."] }),
    );

    expect(html).toContain("Bench Guard has no value.");
  });

  it("labels a search that stopped early", () => {
    expect(render(finished({ incomplete: true }))).toContain(
      "This search stopped early",
    );
    expect(render()).not.toContain("stopped early");
  });

  it("does not judge packages it had no time to simulate", () => {
    const html = render(
      finished({ incomplete: true, offers: [], verified: 0, screened: 4000 }),
    );

    expect(html).toContain("ran out of time before simulating any offers");
    expect(html).toContain("try again</button>");
    expect(html).not.toContain("None of the");
    expect(html).not.toContain("Every offer shown");
  });

  it("keeps offers from an earlier search but says so", () => {
    const notice = "These offers are for an earlier search.";

    expect(render({ draft: { ...searched, expand: false } })).toContain(notice);
    expect(render({ outdated: true })).toContain(notice);
    expect(render()).not.toContain("earlier search");
  });

  it("asks for fresh rosters instead of opening a weakened offer", () => {
    const traded = structuredClone(setup);
    traded.teams[1].players = traded.teams[1].players.filter(
      ({ id }) => id !== "w",
    );
    const html = render({}, traded);

    expect(html).toContain("Rosters changed since this search.");
    expect(html).toContain("reload rosters</button>");
    expect(html).not.toContain("edit this offer");
  });

  it("asks for a new search once the start week has passed", () => {
    const html = render({}, { ...setup, week: result.start_week });

    expect(html).toContain("Week 11 has started.");
    expect(html).not.toContain("edit this offer");
  });

  it.each([
    ["timed_out", "took too long"],
    ["not_queued", "could not be started"],
    ["crashed", "stopped unexpectedly"],
  ])("explains a search that failed with %s", (error, text) => {
    const html = render({
      job: { ...job, state: "failed", result: null, error },
    });

    expect(html).toContain(text);
    expect(html).toContain("try again</button>");
  });

  it("offers fresh rosters when the search refused changed ones", () => {
    const error = {
      code: "roster_changed",
      text: "Rosters changed.",
    } as const;
    const html = render({
      job: { ...job, result: { schema: 1, error: { ...error, players: [] } } },
    });

    expect(html).toContain("Rosters changed.");
    expect(html).toContain("reload rosters</button>");
  });
});
