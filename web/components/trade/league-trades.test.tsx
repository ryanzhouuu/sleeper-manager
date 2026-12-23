/** Check values and unavailable states against the documents relayed by the owner proxy. */
import { renderToStaticMarkup } from "react-dom/server";
import { expect, it, vi } from "vitest";
import setupFixture from "@/test/fixtures/trade-setup.json";
import fixture from "@/test/fixtures/league-trades.json";
import { parseTradeSetup } from "@/lib/trade";
import { parseLeagueTrades, type Report } from "@/lib/league-trades";
import { LeagueHistory, LeagueReport } from "./league-trades";

const setup = parseTradeSetup(setupFixture);
const report = parseLeagueTrades(fixture).result as Report;
const render = (data: Report) =>
  renderToStaticMarkup(<LeagueReport setup={setup} report={data} />);

it("shows each side's net above replacement and highlights the owner's deal", () => {
  const html = render(report);
  expect(html).toContain("My Team (you)");
  expect(html.match(/your trade/g)).toHaveLength(1);
  expect(html).toContain("Best Free Agent (15.5)");
  expect(html).toContain("Projected Lock-In score");
  expect(html).toContain("−2.8");
  expect(html).toContain("+2.8");
  expect(html).toContain("Jaren Jackson Jr.");
  expect(html).toContain("picks or waiver budget excluded");
  expect(html).toContain("Affected totals are");
  expect(html).toContain("Team 5");
  expect(html).toContain("Team 4");
});

it("falls back to raw points without labelling them net value", () => {
  const html = render({ ...report, replacement: null });
  expect(html).toContain("54.4");
  expect(html).toContain("Projected Lock-In total");
  expect(html).not.toContain("net value");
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
