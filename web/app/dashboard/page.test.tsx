import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import fixture from "@/test/fixtures/home.json";
import { parseHomeDocument, type HomeResult } from "@/lib/home";
import type { Viewer } from "@/lib/viewer";
import { commissioner } from "@/test/viewers";
import DashboardPage from "./page";

const loadHome = vi.hoisted(() => vi.fn<() => Promise<HomeResult>>());
const requirePage = vi.hoisted(() =>
  vi.fn<(page: string) => Promise<Viewer | "unavailable">>(),
);

vi.mock("@/lib/viewer-server", () => ({ requirePage }));
vi.mock("next/navigation", () => ({ usePathname: () => "/dashboard" }));

vi.mock("@/lib/home", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/home")>()),
  loadHome,
}));

vi.mock("next/headers", () => ({ headers: async () => new Headers() }));

vi.mock("next/image", () => ({
  default: ({ src, alt }: { src: string; alt: string }) => (
    // eslint-disable-next-line @next/next/no-img-element -- stands in for next/image
    <img src={src} alt={alt} />
  ),
}));

async function render(): Promise<string> {
  return renderToStaticMarkup(await DashboardPage());
}

describe("DashboardPage", () => {
  beforeEach(() => {
    loadHome.mockReset();
    requirePage.mockReset().mockResolvedValue(commissioner);
  });

  it("loads nothing until the viewer may open the page", async () => {
    requirePage.mockRejectedValue(new Error("redirected"));

    await expect(render()).rejects.toThrow("redirected");
    expect(requirePage).toHaveBeenCalledWith("/dashboard");
    expect(loadHome).not.toHaveBeenCalled();
  });

  it("says when the Worker does not answer", async () => {
    requirePage.mockResolvedValue("unavailable");

    expect(await render()).toContain(
      "Could not reach your league. Try again shortly.",
    );
    expect(loadHome).not.toHaveBeenCalled();
  });

  it("puts the lineup first and the schedule tabs in the second column", async () => {
    loadHome.mockResolvedValue({
      status: "ok",
      document: parseHomeDocument(fixture),
    });

    const columns = (await render()).split('<div class="column">');

    expect(columns[0]).toContain('<main class="page split">');
    expect(columns[0]).toContain('href="/analytics"');
    expect(columns).toHaveLength(3);
    expect(columns[1]).toContain("week 3");
    expect(columns[1]).toContain("do this, in order");
    expect(columns[1]).toContain("lineup");
    expect(columns[1]).not.toContain('role="tablist"');
    expect(columns[2]).toContain('role="tablist"');
    expect(columns[2]).toContain("this week");
    expect(columns[2]).toContain("help");
  });

  it("keeps the unavailable page to one column", async () => {
    loadHome.mockResolvedValue({ status: "unavailable" });

    const html = await render();

    expect(html).toContain('<main class="page">');
    expect(html).not.toContain("column");
    expect(html).toContain("league could not be loaded.");
  });

  it("shows lock data unavailable banner", async () => {
    const document = parseHomeDocument(fixture);
    loadHome.mockResolvedValue({
      status: "ok",
      document: { ...document, lock_data: "unavailable" },
    });

    const html = await render();

    expect(html).toContain('role="alert"');
    expect(html).toContain("Lock data unavailable from Sleeper");
  });
});
