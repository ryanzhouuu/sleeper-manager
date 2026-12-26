import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { emptyFinder } from "@/lib/finder-draft";
import { parseTradeSetup } from "@/lib/trade";
import { startFinder } from "@/lib/trade-client";
import setupFixture from "@/test/fixtures/trade-setup.json";
import { TradeApp } from "./trade-app";
import { TradeView } from "./trade-view";

vi.mock("./trade-view", () => ({ TradeView: vi.fn(() => null) }));
vi.mock("@/lib/trade-client", async (original) => ({
  ...(await original<typeof import("@/lib/trade-client")>()),
  startFinder: vi.fn(async () => ({ status: "locked", rejected: false })),
}));

afterEach(() => vi.unstubAllGlobals());

describe("starting a search from the page", () => {
  it("sends the owner key typed into the finder", () => {
    vi.stubGlobal("requestAnimationFrame", vi.fn());
    renderToStaticMarkup(<TradeApp />);
    const { finder } = vi.mocked(TradeView).mock.calls[0][0];
    const draft = emptyFinder(parseTradeSetup(setupFixture));

    finder.onFind(draft, "typed key");

    expect(startFinder).toHaveBeenCalledWith(draft, "typed key");
  });
});
