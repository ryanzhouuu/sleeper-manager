import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { parseTradeSetup } from "@/lib/trade";
import setupFixture from "@/test/fixtures/trade-setup.json";
import { LATER, PENDING_SETUP, SWAP } from "@/test/pending";
import { PendingAssumed, PendingSwitch } from "./pending-switch";

const setup = parseTradeSetup(PENDING_SETUP);

function html(week: number, on = true, league = setup): string {
  return renderToStaticMarkup(
    <PendingSwitch setup={league} week={week} on={on} onToggle={vi.fn()} />,
  ).replaceAll("<!-- -->", "");
}

describe("the switch", () => {
  it("counts the trades each start week includes", () => {
    expect(html(12)).toContain(
      "1 included · 1 not included (processes week 13)",
    );
    expect(html(13)).toContain("2 included<");
    expect(html(10)).toContain("2 not included (process weeks 11 and 13)");
  });

  it("shows whether it is on without counting when it is off", () => {
    expect(html(12)).toMatch(/<input[^>]*role="switch"[^>]*checked=""/);
    expect(html(12, false)).not.toContain('checked=""');
    expect(html(12, false)).not.toContain("included");
  });

  it("lists who goes where, the drops and the week", () => {
    const shown = html(12);

    expect(shown).toContain("processes week 11");
    expect(shown).toContain("processes week 13");
    expect(shown).toContain(
      "My Team</strong> sends Bench Guard, gets Jaren Jackson Jr.",
    );
    expect(shown).toContain("them</strong> sends No Estimate");
    expect(shown).toContain(
      "My Team</strong> gets No Estimate, drops Injured Reserve",
    );
  });

  it("is hidden when nothing is pending", () => {
    expect(html(12, true, parseTradeSetup(setupFixture))).toBe("");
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
