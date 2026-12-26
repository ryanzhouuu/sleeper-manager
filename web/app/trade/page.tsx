import type { Metadata } from "next";
import { SiteNav } from "@/components/site-nav";
import { TradeApp } from "@/components/trade/trade-app";
import { Unreachable } from "@/components/unreachable";
import { requirePage } from "@/lib/viewer-server";
import "@fontsource/iosevka/700.css";
import "./trade.css";
import "./multi-trade.css";
import "./game-log.css";
import "./finder.css";

export const metadata: Metadata = { title: "Trades · Locksmith" };

export default async function TradePage() {
  const viewer = await requirePage("/trade");
  if (viewer === "unavailable") return <Unreachable />;
  return (
    <>
      <SiteNav viewer={viewer} />
      <TradeApp />
    </>
  );
}
