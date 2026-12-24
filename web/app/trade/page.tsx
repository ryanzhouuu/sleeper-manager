import type { Metadata } from "next";
import { TradeApp } from "@/components/trade/trade-app";
import "./trade.css";
import "./multi-trade.css";

export const metadata: Metadata = { title: "Trade · Lock In" };

/** Rosters and offers load in the browser after sign-in, so this shell holds nothing private. */
export default function TradePage() {
  return <TradeApp />;
}
