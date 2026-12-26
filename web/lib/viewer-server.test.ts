import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { commissioner, member, newcomer } from "@/test/viewers";
import { loadViewer, requirePage } from "./viewer-server";

const cookie = vi.hoisted(() => ({ value: "" }));
const fetchMock = vi.fn<typeof fetch>();

vi.mock("next/headers", () => ({
  headers: async () => new Headers({ cookie: cookie.value }),
}));
vi.mock("next/navigation", () => ({
  redirect: (path: string) => {
    throw new Error(`redirect ${path}`);
  },
}));

function answer(viewer: object) {
  fetchMock.mockResolvedValue(Response.json({ status: "viewer", ...viewer }));
}

describe("viewer on the server", () => {
  beforeEach(() => {
    cookie.value = "theme=dark; legends_session=a-b_C9; manager_session=old";
    vi.stubEnv("HOME_URL", "https://worker.test/home");
    vi.stubGlobal("fetch", fetchMock);
    fetchMock.mockReset();
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  it("asks the Worker with only the session cookie", async () => {
    answer(member);

    expect(await loadViewer()).toEqual(member);
    const [url, options] = fetchMock.mock.calls[0];
    expect(String(url)).toBe("https://worker.test/manage");
    expect(new Headers(options?.headers).get("cookie")).toBe(
      "legends_session=a-b_C9",
    );
  });

  it.each([
    ["no answer", () => Promise.reject(new Error("down"))],
    [
      "an outage message",
      async () =>
        Response.json({ status: "message", title: "x" }, { status: 503 }),
    ],
    ["a page of HTML", async () => new Response("<html>")],
  ])(
    "never sends a signed-in person away after %s",
    async (_, implementation) => {
      fetchMock.mockImplementation(implementation);

      expect(await requirePage("/dashboard")).toBe("unavailable");
    },
  );

  it("returns whoever may open the page", async () => {
    answer(commissioner);
    expect(await requirePage("/analytics")).toEqual(commissioner);
    answer(member);
    expect(await requirePage("/trade")).toEqual(member);
  });

  it("sends signed-out people to sign in and come back", async () => {
    answer({ signed_in: false });

    await expect(requirePage("/trade")).rejects.toThrow(
      "redirect /auth/start?next=/trade",
    );
  });

  it("sends everyone else home", async () => {
    answer(member);
    await expect(requirePage("/dashboard")).rejects.toThrow("redirect /");
    answer(newcomer);
    await expect(requirePage("/trade")).rejects.toThrow(/^redirect \/$/);
  });
});
