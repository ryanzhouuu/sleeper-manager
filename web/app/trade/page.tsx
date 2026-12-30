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
import "./cues.css";
import "./pending.css";

export const metadata: Metadata = { title: "Trades · Locksmith" };

export default async function TradePage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const viewer = await requirePage("/trade");
  if (viewer === "unavailable") return <Unreachable />;
  const given = await searchParams;
  const tab = typeof given.tab === "string" ? given.tab : undefined;
  const run =
    viewer.signed_in &&
    viewer.role === "commissioner" &&
    typeof given.run === "string"
      ? given.run
      : undefined;
  return (
    <>
      <SiteNav viewer={viewer} />
      <TradeApp key={run} tab={tab} run={run} />
    </>
  );
}
