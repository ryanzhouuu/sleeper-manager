import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import leagueFixture from "@/test/fixtures/league-trades.json";
import setupFixture from "@/test/fixtures/trade-setup.json";
import tradesFixture from "@/test/fixtures/trades.json";
import { COMMISSIONER_SETUP, PENDING_SETUP, SWAP } from "@/test/pending";
import { parseTrades, parseTradeSetup } from "@/lib/trade";
import { emptyDraft, swapTeams } from "@/lib/trade-draft";
import { emptyFinder } from "@/lib/finder-draft";
import { idleFinder } from "@/test/finder-controls";
import { openRun, parseRun } from "@/lib/opened-run";
import { LOADING, type TradeState } from "@/lib/trade-session";
import { OPENED_OFFER } from "@/test/runs";
import { TradeView } from "./trade-view";

const setup = parseTradeSetup(setupFixture);
const { analyses } = parseTrades(tradesFixture);
const handlers = {
  onReport: vi.fn(),
  onReload: vi.fn(),
  onDraft: vi.fn(),
  onTab: vi.fn(),
  onMember: vi.fn(),
  onSelect: vi.fn(),
  onAnalyze: vi.fn(),
  onEdit: vi.fn(),
  onUntouchables: vi.fn(),
  onPending: vi.fn(),
  onPendingSaved: vi.fn(),
  finder: idleFinder,
};

function render(changes: Partial<TradeState>, tab?: string): string {
  const state: TradeState = {
    phase: "ready",
    message: null,
    setup,
    analyses: [],
    draft: emptyDraft(setup),
    selectedId: null,
    submitting: false,
    people: null,
    member: "",
    opened: null,
    stopped: null,
    pending: true,
    ...changes,
  };
  return renderToStaticMarkup(
    <TradeView state={state} tab={tab} {...handlers} />,
  ).replaceAll("<!-- -->", "");
}

/** Everything a reader sees without opening a pop-up. */
function withoutDialog(html: string): string {
  return html.replace(/<dialog.*?<\/dialog>/gs, "");
}

function delta(value: string, sign: number): string {
  return `<span class="delta" data-sign="${sign}">${value}</span>`;
}

function finishedPair() {
  const [, done] = structuredClone(analyses);
  const { result, request } = done;
  if (!result || "error" in result || "grades" in result || "sides" in request)
    throw new Error("Expected a finished two-team offer");
  return { ...done, request, result };
}

function select(id: string): string {
  return render({ analyses, selectedId: id });
}

describe("before picking", () => {
  it("shows a loading line", () => {
    expect(render({ phase: "loading", setup: null, draft: null })).toContain(
      "loading rosters",
    );
  });

  it("explains an unavailable league and offers to try again", () => {
    const html = render({
      phase: "unavailable",
      setup: null,
      draft: null,
      message: "League unavailable. Try again shortly.",
    });

    expect(html).toContain("League unavailable. Try again shortly.");
    expect(html).toContain("try again</button>");
  });
});

describe("a session that ended", () => {
  const link =
    '<a href="/auth/start?next=/trade">Your session ended. Sign in again.</a>';

  it("links to signing in where the message belongs", () => {
    const message = "Your session ended. Sign in again.";
    const closed = render({
      phase: "unavailable",
      setup: null,
      draft: null,
      message,
    });

    expect(closed).toContain(link);
    expect(closed).not.toContain("try again</button>");
    expect(render({ message })).toContain(link);
  });

  it("stops the progress bar of an analysis it can no longer follow", () => {
    const html = render({
      analyses,
      selectedId: "run1",
      stopped: "Your session ended. Sign in again.",
    });

    expect(html).toContain(link);
    expect(html).not.toContain("progressbar");
  });
});

it("opens untouchables below the tabs where they matter", () => {
  const button = 'aria-label="untouchables"';
  const searcher = { setup: { ...setup, finder_enabled: true } };

  expect(render({})).toContain(button);
  expect(render(searcher, "offer")).toContain(button);
  expect(render(searcher, "finder")).toContain(button);
  expect(render(searcher, "league")).not.toContain(button);
});

describe("picking", () => {
  it("lists both rosters with names intact", () => {
    const html = render({});

    expect(html).toContain("Luka Dončić");
    expect(html).toContain("Jaren Jackson Jr.");
    expect(html).toContain('aria-pressed="false"');
  });

  it("offers a game log beside every rostered player", () => {
    const players = setup.teams
      .filter(({ roster_id }) => [6, 3].includes(roster_id))
      .flatMap((team) => team.players);
    const html = render({});

    for (const { name } of players)
      expect(html).toContain(`aria-label="game log for ${name}"`);
  });

  it("needs a player on each side before analyzing", () => {
    const analyze = /<button[^>]*class="analyze"[^>]*>/;
    const draft = emptyDraft(setup);

    expect(render({}).match(analyze)?.[0]).toContain("disabled");
    expect(
      render({ draft: { ...draft, give: ["a"] } }).match(analyze)?.[0],
    ).toContain("disabled");
    expect(
      render({ draft: { ...draft, give: ["a"], get: ["x"] } }).match(
        analyze,
      )?.[0],
    ).not.toContain("disabled");
  });

  it("shows each player's value, highest first", () => {
    const reversed = structuredClone(setupFixture);
    reversed.teams[0].players.reverse();
    const priced = parseTradeSetup({
      ...reversed,
      league_report: leagueFixture,
    });
    const html = render({ setup: priced });
    const mine = html.slice(html.indexOf('aria-label="players from My Team"'));

    expect(mine.indexOf("Luka")).toBeLessThan(mine.indexOf("Bench"));
    expect(mine).toContain(delta("+64.7", 1));
    expect(mine).toContain(delta("−1.3", -1));
    expect(mine).toContain("<span>n/a</span>");
  });

  it("adds a team from the options under the analyze button", () => {
    const larger = structuredClone(setup);
    larger.teams.push({ roster_id: 7, name: "Third", players: [] });
    const html = render({ setup: larger });

    expect(html.indexOf('class="add-team"')).toBeGreaterThan(
      html.indexOf('class="analyze"'),
    );
  });

  it("shows each player's photo", () => {
    expect(render({})).toContain(
      encodeURIComponent(
        "https://sleepercdn.com/content/nba/players/thumb/a.jpg",
      ),
    );
  });

  it("starts from the signed-in team and never offers a team to itself", () => {
    const [first, second] = render({}).match(/<select.*?<\/select>/gs)!;

    expect(first).toContain('<option value="6" selected="">My Team (you)');
    expect(first).not.toContain('value="3"');
    expect(second).toContain('<option value="3" selected="">them');
    expect(second).not.toContain('value="6"');
  });

  it("takes the team from the account instead of asking", () => {
    expect(render({})).not.toContain("your team <");
    expect(render({})).not.toContain("which team are you?");
  });

  it('calls the signed-in team "you", whoever it is', () => {
    const done = finishedPair();
    done.request.my_roster_id = 6;
    const theirs = parseTradeSetup({ ...setupFixture, me: 3 });
    const html = render({
      setup: theirs,
      draft: emptyDraft(theirs),
      analyses: [done],
      selectedId: "done1",
    });

    expect(html).toContain("them (you)");
    expect(html).not.toContain("My Team (you)");
    expect(html).toContain("My Team and you, week 11");
    expect(html).toContain('<h3 class="label">My Team</h3>');
    expect(html).toContain('<h3 class="label">your team</h3>');
  });

  it("lists the chosen first team's players on the left", () => {
    const html = render({ draft: swapTeams(emptyDraft(setup), setup) });

    expect(html.indexOf("players from them")).toBeLessThan(
      html.indexOf("players from My Team"),
    );
  });

  it("folds the start week away and says when it is not next week", () => {
    const later = { ...emptyDraft(setup), start_week: 13 };

    expect(render({})).toContain("starts next week (11)</summary>");
    expect(render({ draft: later })).toContain("starts week 13</summary>");
    expect(render({})).not.toContain("<details open");
  });

  it("offers start weeks from next week until the playoffs", () => {
    const html = render({});

    expect(html).toContain('<option value="11"');
    expect(html).toContain('<option value="21"');
    expect(html).not.toContain('<option value="10"');
    expect(html).not.toContain('<option value="22"');
  });

  it("shows why a trade was not accepted", () => {
    expect(render({ message: "Trade not analyzed. Pick again." })).toContain(
      "Trade not analyzed. Pick again.",
    );
  });
});

describe("analyses", () => {
  it("shows a loading bar while the analysis runs", () => {
    const html = select("run1");

    expect(html).toContain('role="status"');
    expect(html).toContain('role="progressbar"');
    expect(html).not.toContain("under a minute");
  });

  it("shows the change and range for every period", () => {
    const html = select("done1");

    expect(html).toContain("saved before");
    expect(html).not.toContain("simulation-bar");
    for (const label of ["next 2 weeks", "regular season", "playoffs"])
      expect(html).toContain(label);
    expect(html).toContain("51.3 before, 44.4 after");
    expect(html).toContain("51.3 to 44.4");
    expect(html).toContain(delta("−6.9", -1));
    expect(html).toContain(`${delta("−19.8", -1)} to ${delta("+6.3", 1)}`);
    expect(html).toContain("season so far");
    expect(html).toContain("Jan 9");
    expect(html).toContain("Games through Dec 22");
    expect(html).toContain("No estimate for No Estimate");
  });

  it("distinguishes lineup impact from uneven package values and ties", () => {
    const trades = structuredClone(tradesFixture);
    const result = trades.analyses[1].result!;
    result.give!.push({ id: "b", name: "Bench Guard" });
    Object.assign(result, {
      simulations: { total: 200, improved: 41, unchanged: 10 },
      player_values: {
        replacement: { id: "f", name: "Available Guard", weekly_points: 25.5 },
        weekly_points: { a: 50, b: 23, x: 43.5 },
      },
    });
    const html = render({ ...parseTrades(trades), selectedId: "done1" });
    expect(html).toContain("better in 20.5%");
    expect(html).toContain("same in 5%");
    expect(html).toContain("worse in 74.5%");
    expect(html).toContain("Available Guard");
    expect(html).toContain("43.5 projected");
    expect(html).toContain("previous values");
    for (const value of ["+24.5", "−2.5", "+22.0", "+18.0", "−4.0", "−6.9"])
      expect(html).toContain(value);
  });

  it("sums scaled player values while keeping the projection and simulation distinct", () => {
    const trades = structuredClone(tradesFixture);
    const result = trades.analyses[1].result!;
    Object.assign(result, {
      player_values: {
        replacement: { id: "f", name: "Guard", weekly_points: 25.5 },
        weekly_points: { a: 50, x: 43.5 },
        trade_values: { a: 105.2, x: 73.9 },
      },
    });
    const html = render({ ...parseTrades(trades), selectedId: "done1" });
    for (const value of ["+105.2", "+73.9", "−31.3", "43.5 projected", "−6.9"])
      expect(html).toContain(value);
    expect(html).not.toContain("previous values");
  });

  it("shows a flat projection and avoids pricing against a fictitious replacement", () => {
    const done = finishedPair();
    done.result.periods[3].change = 0;
    done.result.simulations = { total: 200, improved: 0, unchanged: 200 };
    done.result.player_values = {
      replacement: null,
      weekly_points: { a: 30, x: 30 },
    };
    const html = render({ analyses: [done], selectedId: done.id });
    expect(html).toContain("same in 100%");
    expect(html).toContain(delta("0.0", 0));
    expect(html).toContain("No projected free agent");
    expect(html).toContain("30.0");
    expect(html).not.toContain("net player value");
    expect(html).not.toContain("Too close");
  });

  it("names the moved player and offers to reload rosters", () => {
    const html = select("gone1");

    expect(html).toContain("Jaren Jackson Jr. moved");
    expect(html).toContain("reload rosters</button>");
  });

  it("explains a failure and offers a retry", () => {
    const html = select("fail1");

    expect(html).toContain("took too long");
    expect(html).toContain("try again</button>");
  });

  it("shows flips, drops, and pickups when there are any", () => {
    const done = finishedPair();
    done.result.verdict = { code: "helps", text: "Helps your team." };
    done.result.flips = [
      { player: "X", kind: "games", threshold: 0.6, text: "X plays 60%" },
    ];
    done.result.changes.mine.dropped = [{ id: "b", name: "Bench Guard" }];
    done.result.changes.theirs.added = [{ id: "f", name: "Free Agent" }];
    done.result.changes.mine.reserve = {
      count: 2,
      options: ["Ann", "Bo", "Cy"].map((name) => ({ id: name, name })),
    };

    const html = render({ analyses: [done], selectedId: "done1" });

    expect(html).toContain("X plays 60%");
    expect(html).toContain("you drop: Bench Guard");
    expect(html).toContain("them adds: Free Agent");
    expect(html).toContain("you move 2 of Ann, Bo, or Cy to IR");
  });

  it("explains when no tested change reversed the projection", () => {
    const done = finishedPair();
    done.result.verdict = { code: "hurts", text: "Hurts your team." };

    expect(render({ analyses: [done], selectedId: "done1" })).toContain(
      "No single change we tested",
    );
  });

  it("lists recent offers by player and team name", () => {
    const html = render({ analyses });

    expect(html).toContain("Luka Dončić for Jaren Jackson Jr.");
    expect(html).toContain("you and them, week 11");
    expect(html).toContain(delta("−6.9", -1));
    expect(html).not.toContain("too close");
    expect(html).toContain("rosters changed");
  });

  it("names both teams when the offer is about someone else's", () => {
    const done = finishedPair();
    done.request = swapTeams(done.request, setup);
    const { me, them } = done.result;
    Object.assign(done.result, {
      me: them,
      them: me,
      player_values: { replacement: null, weekly_points: { a: 30, x: 30 } },
    });

    const html = render({ analyses: [done], selectedId: done.id });

    expect(html).toContain("them sends");
    expect(html).toContain("them and you, week 11");
    expect(html).toContain("them gets");
    expect(html).not.toContain("you get<");
  });

  it("colors the signed numbers inside a tradeoff sentence", () => {
    const done = finishedPair();
    done.result.verdict = {
      code: "tradeoff",
      text: "Regular season -7.1, playoffs +2.0 points a week.",
    };

    const html = render({ analyses: [done], selectedId: done.id });

    expect(html).toContain(
      `Regular season ${delta("−7.1", -1)}, playoffs ${delta("+2.0", 1)} points`,
    );
  });

  it("keeps definitions in the dialog and out of the results", () => {
    const html = select("done1");

    expect(html).toContain("how to read this</h2>");
    expect(html).toContain("middle 90%");
    expect(html).toContain("no other roster moves");
    for (const definition of ["middle 90%", "minus value sent"])
      expect(withoutDialog(html)).not.toContain(definition);
  });
});

describe("who ran each offer", () => {
  const moment = (at: string) =>
    new Intl.DateTimeFormat("en-US", {
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
    }).format(new Date(at));

  it("lists a member's own offers without names", () => {
    const html = render({ analyses });

    expect(html).toContain('<h2 class="label">your recent offers</h2>');
    expect(html).not.toContain("by you");
    expect(html).not.toContain("Free Agency");
    expect(html).not.toContain("everyone");
  });

  it("tells the commissioner who and when, and filters by person", () => {
    const html = render({
      analyses,
      people: [{ id: "m1", name: "Free Agency" }],
      member: "m1",
    });

    expect(html).toContain('<h2 class="label">recent offers</h2>');
    expect(html).toContain(`by Free Agency, ${moment("2026-12-22T17:50:00Z")}`);
    expect(html).toContain(
      `by Free Agency and you, ${moment("2026-12-22T17:58:00Z")}`,
    );
    expect(html.match(/<br\/>by /g)).toHaveLength(3);
    expect(html).toContain('<option value="">everyone</option>');
    expect(html).toContain('<option value="m1" selected="">Free Agency');
  });
});

describe("an opened run", () => {
  it("names the run above whichever tab is open", () => {
    const run = {
      status: "ok",
      data: openRun(parseRun(OPENED_OFFER)),
    } as const;
    const html = renderToStaticMarkup(
      <TradeView
        state={{
          ...LOADING,
          phase: "ready",
          setup,
          draft: emptyDraft(setup),
        }}
        run={run}
        {...handlers}
      />,
    );

    expect(html).toContain("back to analytics");
    expect(render({})).not.toContain("back to analytics");
  });
});

describe("tabs", () => {
  const open = (html: string) =>
    html.match(/aria-pressed="true"[^>]*>([^<]*)<\/button>/)?.[1];
  const enabled = { setup: { ...setup, finder_enabled: true } };

  it("opens the one a link names, when this person has it", () => {
    expect(open(render({}))).toBe("Build an offer");
    expect(open(render({}, "league"))).toBe("League trades");
    expect(open(render(enabled, "finder"))).toBe("Trade Finder");
    expect(open(render({}, "finder"))).toBe("Build an offer");
    expect(open(render({}, "constructor"))).toBe("Build an offer");
  });

  it("puts the tools below the tabs and keeps a heading for screen readers", () => {
    const html = render(enabled, "finder");
    const row = html.slice(html.indexOf('class="trade-switch"'));

    expect(html).toContain('<h1 class="visually-hidden">trades</h1>');
    expect(row.indexOf("League trades")).toBeLessThan(
      row.indexOf('aria-label="settings"'),
    );
    expect(row.indexOf('aria-label="settings"')).toBeLessThan(
      row.indexOf('aria-label="help"'),
    );
  });
});

describe("pending trades", () => {
  const league = parseTradeSetup({ ...PENDING_SETUP, finder_enabled: true });
  const draft = emptyDraft(league);

  /** Each picker's players, as the page shows them. */
  function pickers(html: string): string[] {
    return html
      .split('aria-label="players from ')
      .slice(1)
      .map((picker) => picker.slice(0, picker.indexOf("</ul>")));
  }

  it("swap both rosters in the offer builder", () => {
    const [mine, theirs] = pickers(render({ setup: league, draft }));

    expect(mine).toContain("Jaren Jackson Jr.");
    expect(mine).not.toContain("Bench Guard");
    expect(theirs).toContain("Bench Guard");
    const off = render({ setup: league, draft, pending: false });
    expect(pickers(off)[0]).toContain("Bench Guard");
    expect(withoutDialog(off)).not.toContain("leaving week");
  });

  it("swap the searching team's roster in the finder", () => {
    const [mine] = pickers(render({ setup: league, draft }, "finder"));

    expect(mine).toContain("Jaren Jackson Jr.");
    expect(mine).toContain("leaving week 13");
    expect(mine).not.toContain("Bench Guard");
  });

  it("leave a picked player in the search once he is not on the team", () => {
    const session = {
      ...idleFinder.session,
      draft: { ...emptyFinder(league), give: ["x"] },
    };
    const page = (pending: boolean) =>
      renderToStaticMarkup(
        <TradeView
          state={{ ...LOADING, phase: "ready", setup: league, draft, pending }}
          tab="finder"
          {...handlers}
          finder={{ ...idleFinder, session }}
        />,
      ).replaceAll("<!-- -->", "");

    expect(page(true)).not.toContain("changed teams");
    expect(page(false)).toContain("Jaren Jackson Jr. changed teams.");
  });

  it("follow the start week", () => {
    const later = { ...draft, start_week: 13 };
    const html = render({ setup: league, draft: later });

    expect(pickers(html)[0]).toContain("No Estimate");
    expect(html).toContain("2 pending trades counted</button>");
  });

  it("have a switch where rosters are picked, and only when there are any", () => {
    const label = "with pending trades";

    expect(render({ setup: league, draft })).toContain(label);
    expect(render({ setup: league, draft }, "finder")).toContain(label);
    expect(render({ setup: league, draft }, "league")).not.toContain(label);
    expect(render({})).not.toContain(label);
  });

  it("say whether they count without opening settings", () => {
    const off = withoutDialog(render({ setup: league, draft, pending: false }));

    expect(off).toContain("2 pending trades, not counted</button>");
    expect(off).not.toContain("with pending trades");
  });

  it("can be entered only by the commissioner, where rosters are picked", () => {
    const button = "+ add a pending trade</button>";
    const own = parseTradeSetup({
      ...COMMISSIONER_SETUP,
      finder_enabled: true,
    });

    expect(render({ setup: own }, "offer")).toContain(button);
    expect(render({ setup: own }, "finder")).toContain(button);
    expect(render({ setup: own }, "league")).not.toContain(button);
    expect(render({ setup: league })).not.toContain(button);
  });

  it("are named beside the result that assumes them", () => {
    const done = finishedPair();
    const saved = { ...done, result: { ...done.result, pending: [SWAP] } };
    const html = render({ analyses: [saved], selectedId: done.id });

    expect(html).toContain("assumes 1 pending trade<");
    expect(html).toContain("Bench Guard");
    expect(select(done.id)).not.toContain("assumes 1");
  });

  it("keep marks on the roster Sleeper has now", () => {
    const html = render({ setup: league, draft });
    const list = html.slice(html.indexOf('class="mark-list"'));

    expect(list.slice(0, list.indexOf("</ul>"))).toContain("Bench Guard");
  });
});

describe("the finder tab", () => {
  const tab = /<button[^>]*>Trade Finder<\/button>/;

  it("appears only when the Worker accepts searches", () => {
    expect(render({})).not.toMatch(tab);
    expect(render({ setup: { ...setup, finder_enabled: false } })).not.toMatch(
      tab,
    );
    expect(render({ setup: { ...setup, finder_enabled: true } })).toMatch(tab);
  });

  it("keeps settings off league trades", () => {
    const enabled = { setup: { ...setup, finder_enabled: true } };
    const button = 'aria-label="settings"';

    expect(render(enabled)).toContain(button);
    expect(render(enabled, "finder")).toContain(button);
    expect(render(enabled, "league")).not.toContain(button);
    expect(render({})).not.toContain(button);
  });

  it("explains its fits only where they can appear", () => {
    const enabled = render({ setup: { ...setup, finder_enabled: true } });

    expect(enabled).toContain("Both teams are projected to improve");
    expect(enabled).not.toContain("Possible fit");
    expect(render({})).not.toContain("Strong fit");
  });
});

it("lets an untouchable player into an offer you build", () => {
  const marked = structuredClone(setup);
  marked.teams[0].players[0].untouchable = true;
  const card = withoutDialog(render({ setup: marked })).match(
    /<li[^>]*data-cue="untouchable".*?<\/li>/s,
  )![0];

  expect(card).toContain("Luka");
  expect(card).not.toContain("disabled");
});

it("ignores a saved trade block setting that Sleeper cannot back", () => {
  const league = { ...setup, finder_enabled: true };
  const saved = JSON.stringify({ on_block_only: true });
  vi.stubGlobal("localStorage", { getItem: () => saved });
  try {
    const usable = render({ setup: league }, "finder");
    const ignored = render(
      { setup: { ...league, trade_block: false } },
      "finder",
    );

    expect(withoutDialog(usable)).toContain("only trade block players");
    expect(usable).not.toContain("trade block is unavailable");
    expect(withoutDialog(ignored)).not.toContain("only trade block players");
    expect(ignored).toContain("Sleeper’s trade block is unavailable");
    expect(ignored).not.toContain("only players on the trade block");
  } finally {
    vi.unstubAllGlobals();
  }
});
