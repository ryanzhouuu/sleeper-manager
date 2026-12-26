import type { Metadata } from "next";
import { AnalyticsApp } from "@/components/analytics/analytics-app";
import { SiteNav } from "@/components/site-nav";
import { Unreachable } from "@/components/unreachable";
import { requirePage } from "@/lib/viewer-server";
import "../trade/trade.css";
import "./analytics.css";

export const metadata: Metadata = { title: "Analytics · Locksmith" };

export default async function AnalyticsPage() {
  const viewer = await requirePage("/analytics");
  if (viewer === "unavailable") return <Unreachable />;
  return (
    <>
      <SiteNav viewer={viewer} />
      <AnalyticsApp />
    </>
  );
}
