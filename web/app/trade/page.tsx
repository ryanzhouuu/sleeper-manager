import type { Metadata } from "next";
import { TradeApp } from "@/components/trade/trade-app";
import "@fontsource/iosevka/700.css";
import "./trade.css";
import "./multi-trade.css";
import "./game-log.css";
import "./finder.css";

export const metadata: Metadata = { title: "Trade · Lock In" };

/** Rosters and offers load in the browser after sign-in, so this shell holds nothing private. */
export default function TradePage() {
  return <TradeApp />;
}
