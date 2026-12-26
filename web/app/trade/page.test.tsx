import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Viewer } from "@/lib/viewer";
import { commissioner, member } from "@/test/viewers";
import TradePage from "./page";

const requirePage = vi.hoisted(() =>
  vi.fn<(page: string) => Promise<Viewer | "unavailable">>(),
);
const TradeApp = vi.hoisted(() => vi.fn<(props: object) => null>(() => null));

vi.mock("@/lib/viewer-server", () => ({ requirePage }));
vi.mock("next/navigation", () => ({ usePathname: () => "/trade" }));
vi.mock("@/components/trade/trade-app", () => ({ TradeApp }));

async function opened(query: Record<string, string | string[]>) {
  renderToStaticMarkup(
    await TradePage({ searchParams: Promise.resolve(query) }),
  );
  return TradeApp.mock.lastCall?.[0];
}

describe("TradePage", () => {
  beforeEach(() => {
    TradeApp.mockClear();
    requirePage.mockReset().mockResolvedValue(commissioner);
  });

  it("opens the tab and run a link names", async () => {
    expect(await opened({ tab: "league" })).toEqual({ tab: "league" });
    expect(await opened({ run: "abc" })).toEqual({ run: "abc" });
    expect(await opened({ run: ["a", "b"], tab: ["a"] })).toEqual({});
  });

  it("gives a member the plain page instead of someone's run", async () => {
    requirePage.mockResolvedValue(member);

    expect(await opened({ run: "abc" })).toEqual({});
  });
});
