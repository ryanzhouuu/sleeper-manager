import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import setupFixture from "@/test/fixtures/trade-setup.json";
import tradesFixture from "@/test/fixtures/trades.json";
import { parseTrades, parseTradeSetup, type Analysis } from "@/lib/trade";
import { emptyDraft } from "@/lib/trade-draft";
import { TradeView, type TradeState } from "./trade-view";

const setup = parseTradeSetup(setupFixture);
const { analyses } = parseTrades(tradesFixture);
const handlers = {
  onReport: vi.fn(),
  onSignIn: vi.fn(),
  onReload: vi.fn(),
  onDraft: vi.fn(),
  onSelect: vi.fn(),
  onAnalyze: vi.fn(),
};

function render(changes: Partial<TradeState>): string {
  const state: TradeState = {
    phase: "ready",
    message: null,
    rejected: false,
    setup,
    analyses: [],
    draft: emptyDraft(setup),
    selectedId: null,
    submitting: false,
    ...changes,
  };
  return renderToStaticMarkup(<TradeView state={state} {...handlers} />);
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

  it("shows only the sign-in form when signed out", () => {
    const html = render({ phase: "login", analyses, selectedId: "done1" });

    expect(html).toContain('type="password"');
    for (const name of ["Dončić", "Jaren Jackson", "My Team"])
      expect(html).not.toContain(name);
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

describe("picking", () => {
  it("lists both rosters with names intact", () => {
    const html = render({});

    expect(html).toContain("Luka Dončić");
    expect(html).toContain("Jaren Jackson Jr.");
    expect(html).toContain('aria-pressed="false"');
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
  it("reports progress and that leaving is safe", () => {
    const html = select("run1");

    expect(html).toContain('role="status"');
    expect(html).toContain("you can leave this page");
  });

  it("shows the verdict, every period, and how to read the range", () => {
    const html = select("done1");

    expect(html).not.toContain("Too close to call");
    expect(html).toContain("saved before");
    expect(html).not.toContain("simulation-bar");
    for (const label of ["next 2 weeks", "regular season", "playoffs"])
      expect(html).toContain(label);
    expect(html).toContain("before → after");
    expect(html).toContain("51.3 → 44.4");
    expect(html).toContain("−6.9");
    expect(html).toContain("−19.8 to +6.3");
    expect(html).toContain("middle 90%");
    expect(html).toContain("no other roster moves");
    expect(html).toContain("season so far");
    expect(html).toContain("Jan 9");
    expect(html).toContain("game data as of Dec 22");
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
    expect(html).toContain("20.5% higher");
    expect(html).toContain("5% unchanged");
    expect(html).toContain("74.5% lower");
    expect(html).toContain("Available Guard");
    expect(html).toContain("Projected Lock-In score");
    for (const value of ["+24.5", "−2.5", "+22.0", "+18.0", "−4.0", "−6.9"])
      expect(html).toContain(value);
  });

  it("shows a flat projection and avoids pricing against a fictitious replacement", () => {
    const [, done] = structuredClone(analyses);
    if (!done.result || "error" in done.result) throw new Error();
    done.result.periods[3].change = 0;
    done.result.simulations = { total: 200, improved: 0, unchanged: 200 };
    done.result.player_values = {
      replacement: null,
      weekly_points: { a: 30, x: 30 },
    };
    const html = render({ analyses: [done], selectedId: done.id });
    expect(html).toContain("100% unchanged");
    expect(html).toContain("No projected free agent");
    expect(html).toContain("30.0");
    expect(html).not.toContain("Net player value");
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
    const [, done] = structuredClone(analyses) as Analysis[];
    if (done.result === null || "error" in done.result) throw new Error();
    done.result.verdict = { code: "helps", text: "Helps your team." };
    done.result.flips = [
      { player: "X", kind: "games", threshold: 0.6, text: "X plays 60%" },
    ];
    done.result.changes.mine.dropped = [{ id: "b", name: "Bench Guard" }];
    done.result.changes.theirs.added = [{ id: "f", name: "Free Agent" }];

    const html = render({ analyses: [done], selectedId: "done1" });

    expect(html).toContain("X plays 60%");
    expect(html).toContain("you drop: Bench Guard");
    expect(html).toContain("they add: Free Agent");
  });

  it("explains when no tested change reversed the projection", () => {
    const [, done] = structuredClone(analyses) as Analysis[];
    if (done.result === null || "error" in done.result) throw new Error();
    done.result.verdict = { code: "hurts", text: "Hurts your team." };

    expect(render({ analyses: [done], selectedId: "done1" })).toContain(
      "No single change we tested",
    );
  });

  it("lists recent analyses by player name", () => {
    const html = render({ analyses });

    expect(html).toContain("Luka Dončić → Jaren Jackson Jr.");
    expect(html).toContain("week 11 · −6.9 pts/week");
    expect(html).not.toContain("too close");
    expect(html).toContain("rosters changed");
  });
});
