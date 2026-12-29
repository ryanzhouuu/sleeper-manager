import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import fixture from "@/test/fixtures/home.json";
import { parseHomeDocument } from "@/lib/home";
import { LineupBlock } from "./lineup-block";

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

  it("tags a row with its decision and leaves the evidence to the plan", () => {
    const [brunson, tatum, bench] = rows(
      renderToStaticMarkup(
        <LineupBlock lineup={document.lineup} timeZone={timeZone} />,
      ),
    );

    expect(brunson).toContain('data-decision="lock">→ Lock 41.5</p>');
    expect(tatum).toContain('data-decision="sacrifice">→ Bench for Cal Bench<');
    expect(bench).not.toContain("data-decision");
    expect(brunson).not.toContain("%");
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
