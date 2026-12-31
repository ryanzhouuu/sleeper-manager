import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { parseTradeSetup } from "@/lib/trade";
import setupFixture from "@/test/fixtures/trade-setup.json";
import { PENDING_SETUP } from "@/test/pending";
import { PendingSwitch } from "./pending-switch";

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

  it("lists each trade with its week", () => {
    expect(html(12)).toContain("processes week 11");
    expect(html(12)).toContain("processes week 13");
  });

  it("is hidden when nothing is pending", () => {
    expect(html(12, true, parseTradeSetup(setupFixture))).toBe("");
  });
});
