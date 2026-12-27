"use client";

/** One bar on every page, with only the pages this person can open. */
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { postProven } from "@/lib/control-client";
import { canOpen, PAGES, type Page, type Viewer } from "@/lib/viewer";

const LABELS: Record<Page, string> = {
  "/trade": "trades",
  "/dashboard": "dashboard",
  "/members": "members",
  "/analytics": "analytics",
};

export function SiteNav({ viewer }: { viewer: Viewer }) {
  const path = usePathname();
  const current = (page: string) => (page === path ? "page" : undefined);
  return (
    <header className="site-nav">
      <Link className="brand" href="/" aria-current={current("/")}>
        locksmith
      </Link>
      <nav className="links" aria-label="Pages">
        {PAGES.filter((page) => canOpen(viewer, page)).map((page) => (
          <Link key={page} href={page} aria-current={current(page)}>
            {LABELS[page]}
          </Link>
        ))}
      </nav>
      {viewer.signed_in ? (
        <>
          {viewer.member_status === "approved" ? (
            <span className="who">{viewer.team ?? viewer.name}</span>
          ) : null}
          <SignOut />
        </>
      ) : null}
    </header>
  );
}

/** A full load clears rosters, offers and searches still held by the page. */
function SignOut() {
  const [failed, setFailed] = useState(false);

  async function leave() {
    setFailed(false);
    try {
      await postProven("logout", {});
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- must be a full load
      window.location.assign("/");
    } catch {
      setFailed(true);
    }
  }

  return (
    <>
      {failed ? <span role="alert">could not sign out</span> : null}
      <button
        type="button"
        className="out"
        aria-label="sign out"
        title="sign out"
        onClick={() => void leave()}
      >
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M10 4H5v16h5M9 12h11M16 8l4 4-4 4" />
        </svg>
      </button>
    </>
  );
}
