import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { loadLeagueName } from "./league-server";

const fetchMock = vi.fn<typeof fetch>();

describe("loadLeagueName", () => {
  beforeEach(() => {
    vi.stubEnv("HOME_URL", "https://worker.test/home");
    vi.stubGlobal("fetch", fetchMock);
    fetchMock.mockReset();
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  it("reads the name and keeps it for an hour", async () => {
    fetchMock.mockResolvedValue(
      Response.json({ status: "league", name: "Test League" }),
    );

    expect(await loadLeagueName()).toBe("Test League");
    const [url, options] = fetchMock.mock.calls[0];
    expect(String(url)).toBe("https://worker.test/manage/league");
    expect(options).toMatchObject({ next: { revalidate: 3600 } });
  });

  it.each([
    ["no answer", () => Promise.reject(new Error("down"))],
    [
      "an outage message",
      async () =>
        Response.json({ status: "message", title: "x" }, { status: 503 }),
    ],
    ["a page of HTML", async () => new Response("<html>")],
    ["no name", async () => Response.json({ status: "league" })],
  ])("goes without a name after %s", async (_, implementation) => {
    fetchMock.mockImplementation(implementation);

    expect(await loadLeagueName()).toBeNull();
  });
});
