import type { Metadata } from "next";
import { MembersApp } from "@/components/members/members-app";
import { SiteNav } from "@/components/site-nav";
import { Unreachable } from "@/components/unreachable";
import { requirePage } from "@/lib/viewer-server";
import "../trade/trade.css";
import "../trade/finder.css";
import "./members.css";

export const metadata: Metadata = { title: "Members · Locksmith" };

export default async function MembersPage() {
  const viewer = await requirePage("/members");
  if (viewer === "unavailable") return <Unreachable />;
  return (
    <>
      <SiteNav viewer={viewer} />
      <MembersApp />
    </>
  );
}
