/** One box for each page or trade tab the viewer can open. */
import Link from "next/link";
import { canOpen, type Viewer } from "@/lib/viewer";
import { Greeting } from "./welcome";

export function Doors({
  viewer,
  league,
}: {
  viewer: Viewer;
  league: string | null;
}) {
  if (!viewer.signed_in) return null;
  const waiting = viewer.waiting
    ? `${viewer.waiting} waiting for your approval.`
    : "Everyone who has joined.";
  return (
    <>
      <div className="welcome">
        <Greeting league={league} />
      </div>
      <nav className="doors" aria-label="Tools">
        <Door
          href="/trade?tab=offer"
          name="build an offer"
          detail="See how a trade changes both teams."
        />
        {viewer.finder ? (
          <Door
            href="/trade?tab=finder"
            name="trade finder"
            detail="Search for deals that help both teams."
          />
        ) : null}
        <Door
          href="/trade?tab=league"
          name="league trades"
          detail="Every completed deal and who came out ahead."
        />
        {canOpen(viewer, "/dashboard") ? (
          <Door
            href="/dashboard"
            name="dashboard"
            detail="Your matchup, lineup and this week’s plan."
          />
        ) : null}
        {canOpen(viewer, "/members") ? (
          <Door href="/members" name="members" detail={waiting} />
        ) : null}
        {canOpen(viewer, "/analytics") ? (
          <Door
            href="/analytics"
            name="analytics"
            detail="Who is using what, and everything they ran."
          />
        ) : null}
      </nav>
    </>
  );
}

function Door({
  href,
  name,
  detail,
}: {
  href: string;
  name: string;
  detail: string;
}) {
  return (
    <Link href={href}>
      <b>{name}</b>
      <span className="pick-detail">{detail}</span>
    </Link>
  );
}
