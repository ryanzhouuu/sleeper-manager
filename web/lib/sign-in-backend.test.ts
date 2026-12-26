import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { GET as callback } from "@/app/auth/callback/route";
import { GET as start } from "@/app/auth/start/route";

const fetchMock = vi.fn<typeof fetch>();
const GOOGLE = "https://accounts.google.com/o/oauth2/v2/auth?state=s";
const SESSION =
  "legends_session=a-b_C; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=2592000";
const ATTEMPT =
  "legends_signin=s.n.1; Path=/auth; HttpOnly; Secure; SameSite=Lax; Max-Age=600";

function visit(path: string, cookie = "") {
  return new Request(`https://app.test${path}`, { headers: { cookie } });
}

function redirect(location: string | null, ...cookies: string[]) {
  const headers = new Headers(location === null ? {} : { location });
  for (const cookie of cookies) headers.append("set-cookie", cookie);
  fetchMock.mockResolvedValue(new Response(null, { status: 302, headers }));
}

describe("sign-in through the Worker", () => {
  beforeEach(() => {
    vi.stubEnv("HOME_URL", "https://worker.test/home");
    vi.stubGlobal("fetch", fetchMock);
    fetchMock.mockReset();
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  it("starts at Google and keeps the attempt cookie", async () => {
    redirect(GOOGLE, ATTEMPT);

    const response = await start(
      visit("/auth/start?next=/trade&extra=1", "legends_session=a; other=b"),
    );

    expect(response.status).toBe(302);
    expect(response.headers.get("location")).toBe(GOOGLE);
    expect(response.headers.getSetCookie()).toEqual([ATTEMPT]);
    expect(response.headers.get("cache-control")).toBe("no-store");
    const [url, options] = fetchMock.mock.calls[0];
    expect(String(url)).toBe("https://worker.test/auth/start?next=%2Ftrade");
    expect(options?.redirect).toBe("manual");
    expect(new Headers(options?.headers).get("cookie")).toBeNull();
  });

  it("finishes with only the attempt cookie and installs the session", async () => {
    redirect("/trade", SESSION, "tracker=1; Path=/");

    const response = await callback(
      visit(
        "/auth/callback?code=4%2Fabc&state=s&scope=email&authuser=0",
        "legends_signin=s-1.n_2.1; legends_session=old; other=b",
      ),
    );

    expect(response.headers.get("location")).toBe("/trade");
    expect(response.headers.getSetCookie()).toEqual([SESSION]);
    const [url, options] = fetchMock.mock.calls[0];
    expect(String(url)).toBe(
      "https://worker.test/auth/callback?code=4%2Fabc&state=s",
    );
    expect(new Headers(options?.headers).get("cookie")).toBe(
      "legends_signin=s-1.n_2.1",
    );
  });

  it.each([
    "/",
    "/dashboard",
    "/members",
    "/analytics",
    "/?sign-in=expired",
    "/?sign-in=not-set-up",
  ])("returns to a known page: %s", async (location) => {
    redirect(location);

    const response = await callback(visit("/auth/callback?error=x&state=s"));

    expect(response.headers.get("location")).toBe(location);
  });

  it.each([
    "https://accounts.google.com.evil.test/",
    "https://accounts.google.com@evil.test/",
    "http://accounts.google.com/",
    "//evil.test",
    "/\\evil.test",
    "/manage",
    "/trade?sign-in=<script>",
    "/trade?next=x",
    "https://evil.test/trade",
    null,
  ])("refuses to follow %s", async (location) => {
    redirect(location, SESSION);

    const response = await callback(visit("/auth/callback?code=c&state=s"));

    expect(response.status).toBe(302);
    expect(response.headers.get("location")).toBe("/?sign-in=unavailable");
    expect(response.headers.getSetCookie()).toEqual([]);
  });

  it("goes home when the Worker does not answer", async () => {
    fetchMock.mockRejectedValue(new Error("down"));
    expect((await start(visit("/auth/start"))).headers.get("location")).toBe(
      "/?sign-in=unavailable",
    );

    fetchMock.mockResolvedValue(new Response("oops", { status: 500 }));
    expect((await start(visit("/auth/start"))).headers.get("location")).toBe(
      "/?sign-in=unavailable",
    );
  });
});
