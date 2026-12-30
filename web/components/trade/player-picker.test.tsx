import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { parseLeagueTrades, type Report } from "@/lib/league-trades";
import { parseTradeSetup, type TradePlayer } from "@/lib/trade";
import leagueFixture from "@/test/fixtures/league-trades.json";
import fixture from "@/test/fixtures/trade-setup.json";
import { PlayerPicker } from "./player-picker";

const report = parseLeagueTrades(leagueFixture).result as Report;

/** The card of Luka, the first player on the first team. */
function card(
  marks: Partial<TradePlayer>,
  props: {
    chosen?: string[];
    full?: boolean;
    blocked?: (player: TradePlayer) => boolean;
  } = {},
): string {
  const [team] = structuredClone(parseTradeSetup(fixture).teams);
  Object.assign(team.players[0], marks);
  const html = renderToStaticMarkup(
    <PlayerPicker
      team={team}
      report={report}
      chosen={[]}
      onToggle={vi.fn()}
      {...props}
    />,
  );
  return html.match(/<li.*?<\/li>/gs)!.find((li) => li.includes("Luka"))!;
}

function pickButton(html: string): string {
  return html.match(/<button[^>]*class="pick"[^>]*>/)![0];
}

describe("an untouchable player's card", () => {
  const html = card({ untouchable: true });

  it("carries the cue for eyes, pointers and screen readers", () => {
    expect(html).toMatch(/^<li[^>]*data-cue="untouchable"/);
    expect(html).toMatch(/^<li[^>]*title="untouchable"/);
    expect(html).toMatch(/<svg[^>]*aria-hidden="true"/);
    expect(html).toContain('<span class="visually-hidden">untouchable</span>');
  });

  it("keeps the game log and value", () => {
    expect(html).toContain('aria-label="game log for Luka Dončić"');
    expect(html).toContain('class="delta"');
  });

  it("wins over the trade block and says nothing about it", () => {
    const both = card({ untouchable: true, on_block: true });

    expect(both).toBe(html);
  });

  it("leaves other cards without a cue", () => {
    expect(card({})).not.toContain("data-cue");
    expect(card({})).not.toContain("untouchable");
  });
});

it("a player on the trade block has his own cue and can be picked", () => {
  const html = card(
    { on_block: true },
    { blocked: (player) => player.untouchable },
  );

  expect(html).toMatch(/^<li[^>]*data-cue="block"/);
  expect(html).toMatch(/^<li[^>]*title="on the trade block"/);
  expect(html).toContain(
    '<span class="visually-hidden">on the trade block</span>',
  );
  expect(html.match(/<svg.*?<\/svg>/s)![0]).not.toBe(
    card({ untouchable: true }).match(/<svg.*?<\/svg>/s)![0],
  );
  expect(pickButton(html)).not.toContain("disabled");
});

describe("pending trades", () => {
  it("says who has just arrived", () => {
    const html = card({ pending: true });

    expect(html).toMatch(/class="pick-detail">[^<]*pending/);
    expect(pickButton(html)).not.toContain("disabled");
    expect(card({})).not.toContain("pending");
  });

  it("keeps a player who leaves later from being picked, not removed", () => {
    const html = card({ leaving: 13 });

    expect(html).toContain("leaving week 13");
    expect(pickButton(html)).toContain("disabled");
    expect(pickButton(card({ leaving: 13 }, { chosen: ["a"] }))).not.toContain(
      "disabled",
    );
  });
});

describe("picking", () => {
  const blocked = (player: TradePlayer) => player.untouchable;

  it("is open to everyone unless the caller blocks a player", () => {
    expect(pickButton(card({ untouchable: true }))).not.toContain("disabled");
    expect(pickButton(card({ untouchable: true }, { blocked }))).toContain(
      "disabled",
    );
    expect(pickButton(card({}, { blocked }))).not.toContain("disabled");
  });

  it("always lets a picked player be removed", () => {
    const picked = { chosen: ["a"], full: true, blocked };

    expect(pickButton(card({ untouchable: true }, picked))).not.toContain(
      "disabled",
    );
  });
});
