import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { PendingTrade } from "@/lib/pending";
import { parseTradeSetup } from "@/lib/trade";
import setupFixture from "@/test/fixtures/trade-setup.json";
import { LATER, PENDING_SETUP, SWAP } from "@/test/pending";
import { PendingAssumed, PendingCard } from "./pending-card";

const setup = parseTradeSetup(PENDING_SETUP);

/** Each team's column as its text, with the photos left out. */
function columns(trade: PendingTrade): string[] {
  const html = renderToStaticMarkup(
    <PendingCard trade={trade} setup={setup} />,
  );
  return html
    .match(/<section>.*?<\/section>/gs)!
    .map((column) => column.replace(/<[^>]*>/g, " ").replace(/\s+/g, " "))
    .map((column) => column.trim());
}

describe("a trade in review", () => {
  it("shows each player once, under the team that gets him", () => {
    expect(columns(SWAP)).toEqual([
      "My Team gets Jaren Jackson Jr.",
      "them gets Bench Guard",
    ]);
  });

  it("marks drops and says when a team gets no one", () => {
    expect(columns(LATER)).toEqual([
      "them gets no players",
      "My Team gets No Estimate Injured Reserve dropped",
    ]);
  });

  it("says who sent each player once three teams trade", () => {
    const [mine, theirs] = SWAP.sides;
    const trade = {
      ...SWAP,
      sides: [
        { ...mine, get: ["y"] },
        { ...theirs, give: ["x", "y"] },
        { roster_id: 7, give: [], get: ["x"], drops: [] },
      ],
      names: { ...SWAP.names, y: "No Estimate" },
    };

    expect(columns(trade)).toEqual([
      "My Team gets No Estimate from them",
      "them gets Bench Guard from My Team",
      "Team 7 gets Jaren Jackson Jr. from them",
    ]);
  });

  it("shows photos and the week it processes", () => {
    const html = renderToStaticMarkup(
      <PendingCard trade={SWAP} setup={setup} note="not counted" />,
    ).replaceAll("<!-- -->", "");

    expect(html).toContain("processes week 11 · not counted");
    expect(html.match(/<img/g)).toHaveLength(2);
  });
});

describe("what a result assumes", () => {
  const assumed = (trades: (typeof SWAP)[], league = setup) =>
    renderToStaticMarkup(
      <PendingAssumed trades={trades} setup={league} />,
    ).replaceAll("<!-- -->", "");

  it("counts its trades and says nothing for none", () => {
    expect(assumed([SWAP])).toContain("assumes 1 pending trade<");
    expect(assumed([SWAP, LATER])).toContain("assumes 2 pending trades<");
    expect(assumed([])).toBe("");
  });

  it("still names everyone after the trades and players are gone", () => {
    const later = parseTradeSetup(setupFixture);
    later.teams.forEach((team) => (team.players = []));

    expect(assumed([SWAP], later)).toContain("Bench Guard");
  });
});
