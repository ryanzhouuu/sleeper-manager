import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Viewer } from "@/lib/viewer";
import { commissioner, member, newcomer } from "@/test/viewers";
import { SiteNav } from "./site-nav";

const path = vi.hoisted(() => ({ current: "/" }));

vi.mock("next/navigation", () => ({ usePathname: () => path.current }));

function render(viewer: Viewer): string {
  return renderToStaticMarkup(<SiteNav viewer={viewer} />);
}

function links(html: string): string[] {
  return [...html.matchAll(/<a[^>]*href="([^"]*)"[^>]*>([^<]*)</g)].map(
    ([, href, text]) => `${text} ${href}`,
  );
}

describe("SiteNav", () => {
  beforeEach(() => {
    path.current = "/";
  });

  it("links the commissioner to every page and members to trades", () => {
    expect(links(render(commissioner))).toEqual([
      "locksmith /",
      "trades /trade",
      "dashboard /dashboard",
      "members /members",
      "analytics /analytics",
    ]);
    expect(links(render({ ...member, finder: true }))).toEqual([
      "locksmith /",
      "trades /trade",
    ]);
  });

  it("shows only the name of the tool when signed out", () => {
    const html = render({ signed_in: false });

    expect(links(html)).toEqual(["locksmith /"]);
    expect(html).not.toContain("sign out");
  });

  it("lets someone waiting for a team sign out", () => {
    const html = render({
      ...newcomer,
      member_status: "pending",
      team: "geeg",
    });

    expect(links(html)).toEqual(["locksmith /"]);
    expect(html).toContain('aria-label="sign out"');
    expect(html).not.toContain("geeg");
  });

  it("names the team, or the person before their team is known", () => {
    expect(render(member)).toContain("free agency");
    expect(render({ ...commissioner, team: null })).toContain("Owner");
  });

  it.each([
    ["/", "locksmith"],
    ["/members", "members"],
  ])("marks the current page at %s", (current, text) => {
    path.current = current;

    const marked = render(commissioner).match(
      /<a[^>]*aria-current="page"[^>]*>([^<]*)</g,
    );

    expect(marked).toHaveLength(1);
    expect(marked?.[0]).toContain(`>${text}<`);
  });
});
