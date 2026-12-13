import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import fixture from "@/test/fixtures/home.json";
import { parseHomeDocument } from "@/lib/home";
import { LineupBlock, PlanBlock } from "./lineup-block";

vi.mock("next/image", () => ({
  default: ({ src, alt }: { src: string; alt: string }) => (
    // eslint-disable-next-line @next/next/no-img-element -- stands in for next/image
    <img src={src} alt={alt} />
  ),
}));

const document = parseHomeDocument(fixture);
const timeZone = document.league.timezone;

function rows(html: string): string[] {
  return html.split('<li class="lineup-row"').slice(1);
}

describe("LineupBlock", () => {
  it("renders lineup rows in slot order with game states", () => {
    const html = renderToStaticMarkup(
      <LineupBlock lineup={document.lineup} timeZone={timeZone} />,
    );
    const [brunson, tatum, bench] = rows(html);

    expect(brunson).toContain("PG");
    expect(brunson).toContain("Jalen Brunson");
    expect(brunson).toContain("vs TOR");
    expect(brunson).toContain("41.5");
    expect(brunson).toContain("lockable");
    expect(brunson).toContain("@ MIA");
    expect(brunson).toContain("upcoming");
    expect(tatum).toContain("UTIL");
    expect(bench).toContain("BN");
    expect(bench).toContain("unverified");
  });

  it("renders each game as a state-tagged box with the opponent logo", () => {
    const brunson = rows(
      renderToStaticMarkup(
        <LineupBlock lineup={document.lineup} timeZone={timeZone} />,
      ),
    )[0];

    expect(brunson).toContain('class="game-box" data-state="lockable"');
    expect(brunson).toContain('class="game-box" data-state="upcoming"');
    expect(brunson).toContain(
      'src="https://a.espncdn.com/i/teamlogos/nba/500/tor.png" alt="TOR"',
    );
  });

  it("sizes every game box for the player with the most games", () => {
    const html = renderToStaticMarkup(
      <LineupBlock lineup={document.lineup} timeZone={timeZone} />,
    );

    expect(html).toContain('<ul class="lineup" style="--games:2"');
  });

  it("places the decision above the game boxes", () => {
    const tatum = rows(
      renderToStaticMarkup(
        <LineupBlock lineup={document.lineup} timeZone={timeZone} />,
      ),
    )[1];

    expect(tatum.indexOf('class="decision"')).toBeGreaterThan(-1);
    expect(tatum.indexOf('class="decision"')).toBeLessThan(
      tatum.indexOf('class="lineup-games"'),
    );
  });

  it("shows how often each side of a lock wins", () => {
    const brunson = rows(
      renderToStaticMarkup(
        <LineupBlock lineup={document.lineup} timeZone={timeZone} />,
      ),
    )[0];

    expect(brunson).toContain("alt 30.2 · wins 81% vs 16%");
  });

  it("shows a sacrifice decision with before and after totals", () => {
    const tatum = rows(
      renderToStaticMarkup(
        <LineupBlock lineup={document.lineup} timeZone={timeZone} />,
      ),
    )[1];

    expect(tatum).toContain('data-decision="sacrifice"');
    expect(tatum).toContain("Bench for Cal — gives up 19.1 vs PHI");
    expect(tatum).toContain("300.0 → 312.5");
    expect(tatum).toContain("alt 27.4");
    expect(tatum).toContain("70%");
  });

  it("shows override buttons only on unverified games", () => {
    const html = renderToStaticMarkup(
      <LineupBlock lineup={document.lineup} timeZone={timeZone} />,
    );
    const [brunson, tatum, bench] = rows(html);

    expect(bench).toContain("Was starting at tipoff");
    expect(bench).toContain("Was benched at tipoff");
    expect(brunson).not.toContain("tipoff");
    expect(tatum).not.toContain("tipoff");
  });

  it("says when the lineup is empty", () => {
    expect(
      renderToStaticMarkup(<LineupBlock lineup={[]} timeZone={timeZone} />),
    ).toContain("no lineup yet.");
  });
});

describe("PlanBlock", () => {
  it("shows the team total before and after the plan with its range", () => {
    const html = renderToStaticMarkup(<PlanBlock plan={document.plan} />);

    expect(html).toContain("300.0 → 312.5");
    expect(html).toContain("medium confidence");
    expect(html).toContain("290.0–335.0");
  });

  it("omits the block without a plan total", () => {
    const html = renderToStaticMarkup(
      <PlanBlock plan={{ ...document.plan, team_after: null }} />,
    );

    expect(html).toBe("");
  });

  it("labels a partial total with the games it leaves out", () => {
    const html = renderToStaticMarkup(
      <PlanBlock
        plan={{
          ...document.plan,
          team_after: null,
          p10: null,
          p90: null,
          team_partial: 360.2,
          unscored: ["LaMelo Ball", null],
        }}
      />,
    );

    expect(html).toContain("300.0 → 360.2");
    expect(html).toContain("medium confidence");
    expect(html).toContain("not counting, no final score yet: LaMelo Ball, —");
  });

  it("shows the all-pass total and why the projection is withheld", () => {
    const html = renderToStaticMarkup(
      <PlanBlock
        plan={{
          ...document.plan,
          team_after: null,
          team_before: 426.05,
          undecided: [
            {
              name: "LaMelo Ball",
              pass_confidence: 0.27,
              lock_confidence: 0.73,
              lock_vs_best_pass_confidence: 0.55,
            },
            {
              name: "Ace Bailey",
              pass_confidence: 0.66,
              lock_confidence: 0.34,
              lock_vs_best_pass_confidence: null,
            },
          ],
        }}
      />,
    );

    expect(html).toContain("team 426.1 if passed");
    expect(html).toContain("undecided finals too close to call");
    expect(html).toContain(
      "LaMelo Ball · lock beats pass 73% · beats best plan without 55% · pass wins 27%",
    );
    expect(html).toContain("Ace Bailey · lock beats pass 34% · pass wins 66%");
  });
});
