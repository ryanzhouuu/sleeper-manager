/** Check values and unavailable states against the documents relayed by the proxy. */
import { renderToStaticMarkup } from "react-dom/server";
import { expect, it, vi } from "vitest";
import setupFixture from "@/test/fixtures/trade-setup.json";
import fixture from "@/test/fixtures/league-trades.json";
import { parseTradeSetup } from "@/lib/trade";
import { parseLeagueTrades, type Report } from "@/lib/league-trades";
import { LeagueReport } from "./league-report";
import { LeagueHistory } from "./league-trades";

const setup = parseTradeSetup(setupFixture);
const report = parseLeagueTrades(fixture).result as Report;
const render = (data: Report) =>
  renderToStaticMarkup(<LeagueReport setup={setup} report={data} />).replaceAll(
    "<!-- -->",
    "",
  );

it("shows each side's net above replacement and marks your deal", () => {
  const html = render(report);
  expect(html.match(/your trade/g)).toHaveLength(1);
  expect(html).toContain('data-sign="-1">−2.8');
  expect(html).toContain('data-sign="1">+2.8');
  expect(html).toContain("got Jaren Jackson Jr.");
  expect(html).toContain("picks or waiver budget excluded");
  expect(html).toContain("n/a");
  expect(html).toContain("Team 5");
  expect(html).toContain("Team 4");
  expect(html).toContain("my trades");
});

it("prices the newest trade in the side panel until another is chosen", () => {
  const html = render(report);
  expect(html).toContain('aria-label="week 9 trade"');
  expect(html).not.toContain('aria-label="week 7 trade"');
  expect(html).toContain("you received");
  expect(html).toContain("40.2 projected");
});

it("shows no cues on finished trades", () => {
  const marked = structuredClone(setup);
  for (const team of marked.teams)
    for (const player of team.players) player.untouchable = true;
  const html = renderToStaticMarkup(
    <LeagueReport setup={marked} report={report} />,
  );

  expect(html).toContain("game log for");
  expect(html).not.toContain("data-cue");
});

it("shows what each team sent when more than two teams trade", () => {
  const html = render({ ...report, trades: [report.trades[1]] });
  expect(html).toContain("them sent");
  expect(html).toContain("no projection");
  expect(html).not.toContain("face-off");
});

it("ranks every team by the net value of its trades", () => {
  const html = render(report);
  const ranking = html.slice(html.indexOf("who has won the trades"));
  expect(ranking.indexOf(">them")).toBeLessThan(ranking.indexOf(">you"));
  expect(ranking).toContain("2 trades");
});

it("falls back to raw points without calling them net value or ranking them", () => {
  const html = render({ ...report, replacement: null });
  expect(html).toContain("54.4");
  expect(html).toContain("projected Lock-In total");
  expect(html).not.toContain("net value");
  expect(html).not.toContain("data-sign");
  expect(html).not.toContain("who has won");
});

it("handles a season without completed deals", () => {
  expect(render({ ...report, trades: [] })).toContain("No completed trades");
});

it.each([
  ["2026-12-22T18:09:59Z", false],
  ["2026-12-22T18:10:00Z", true],
])("renders the saved report immediately at %s", (now, stale) => {
  vi.useFakeTimers();
  try {
    vi.setSystemTime(new Date(now));
    const cached = parseTradeSetup({ ...setupFixture, league_report: fixture });
    const html = renderToStaticMarkup(
      <LeagueHistory setup={cached} onReport={vi.fn()} />,
    );
    expect(html).toContain(fixture.saved_at);
    expect(html).toContain("Jaren Jackson Jr.");
    expect(html).not.toContain("loading completed");
    expect(html.includes("refreshing…")).toBe(stale);
  } finally {
    vi.useRealTimers();
  }
});

it("shows the initial loading state when no report has been saved", () => {
  const html = renderToStaticMarkup(
    <LeagueHistory setup={setup} onReport={vi.fn()} />,
  );
  expect(html).toContain("loading completed");
  expect(html).not.toContain("refreshing…");
});
