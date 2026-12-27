import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { Viewer } from "@/lib/viewer";
import { commissioner, member, newcomer } from "@/test/viewers";
import HomePage from "./page";

const loadViewer = vi.hoisted(() =>
  vi.fn<() => Promise<Viewer | "unavailable">>(),
);

const loadLeagueName = vi.hoisted(() => vi.fn<() => Promise<string | null>>());

vi.mock("@/lib/viewer-server", () => ({ loadViewer }));
vi.mock("@/lib/league-server", () => ({ loadLeagueName }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/",
  useRouter: () => ({ refresh: () => undefined }),
}));

async function render(
  viewer: Viewer | "unavailable",
  query: Record<string, string | string[]> = {},
  league: string | null = "Test League",
): Promise<string> {
  loadLeagueName.mockResolvedValue(league);
  loadViewer.mockResolvedValue(viewer);
  return renderToStaticMarkup(
    await HomePage({ searchParams: Promise.resolve(query) }),
  );
}

function doors(html: string): string[] {
  const list = html.slice(html.indexOf('class="doors"'));
  return [...list.matchAll(/href="([^"]*)"/g)].map(([, href]) => href);
}

describe("HomePage", () => {
  it("offers only sign-in when signed out", async () => {
    const html = await render({ signed_in: false });

    expect(html).toContain("Test League");
    expect(html).toContain(
      "Sign in and claim your team to use the trade tools.",
    );
    expect(html).toContain('href="/auth/start?next=/"');
    expect(html).toContain("continue with google");
    expect(html).not.toContain('role="alert"');
    expect(html).not.toContain("doors");
  });

  it.each([{ signed_in: false } as const, member])(
    "greets people by league, or by tool when the name is missing: %#",
    async (viewer) => {
      expect(await render(viewer)).toContain(
        '<h1>Welcome to <span class="league">Test League</span></h1>',
      );
      expect(await render(viewer, {}, null)).toContain(
        "<h1>Welcome to Locksmith</h1>",
      );
    },
  );

  it.each([
    ["cancelled", "Sign-in was cancelled."],
    ["expired", "Sign-in expired. Try again."],
    ["unavailable", "Google did not answer. Try again shortly."],
    ["unverified", "Verify your Google email first."],
    ["not-set-up", "Sign-in is not set up yet."],
  ])("explains a sign-in that was %s", async (reason, text) => {
    const html = await render({ signed_in: false }, { "sign-in": reason });

    expect(html).toContain(`<p role="alert">${text}</p>`);
  });

  it.each(["<b>hello</b>", "constructor", ["expired", "cancelled"]])(
    "ignores an unknown reason: %s",
    async (reason) => {
      const html = await render({ signed_in: false }, { "sign-in": reason });

      expect(html).not.toContain('role="alert"');
      expect(html).not.toContain("hello");
    },
  );

  it("shows members the tools they can use", async () => {
    expect(doors(await render(member))).toEqual([
      "/trade?tab=offer",
      "/trade?tab=league",
    ]);
    expect(doors(await render({ ...member, finder: true }))).toEqual([
      "/trade?tab=offer",
      "/trade?tab=finder",
      "/trade?tab=league",
    ]);
  });

  it("shows the commissioner everything and how many claims wait", async () => {
    const html = await render(commissioner);

    expect(doors(html)).toEqual([
      "/trade?tab=offer",
      "/trade?tab=finder",
      "/trade?tab=league",
      "/dashboard",
      "/members",
      "/analytics",
    ]);
    expect(html).toContain("2 waiting for your approval.");
    expect(await render({ ...commissioner, waiting: 0 })).toContain(
      "Everyone who has joined.",
    );
  });

  it.each(["new", "pending", "declined", "removed"] as const)(
    "asks %s people for a team instead of opening tools",
    async (member_status) => {
      const html = await render({ ...newcomer, member_status, team: "geeg" });

      expect(html).toContain("signed in as sam@example.com");
      expect(html).not.toContain("doors");
    },
  );

  it("reports an outage instead of asking people to sign in", async () => {
    const html = await render("unavailable");

    expect(html).toContain("Could not reach your league. Try again shortly.");
    expect(html).not.toContain("continue with google");
  });
});
