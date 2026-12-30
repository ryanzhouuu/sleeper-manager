import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  GET as ownerGet,
  POST as ownerPost,
} from "@/app/manage/api/[operation]/route";
import { GET as logGet } from "@/app/manage/api/game-log/route";
import { GET as leagueGet } from "@/app/manage/api/league-trades/route";
import { GET as setupGet } from "@/app/manage/api/trade-setup/route";
import { GET as finderGet } from "@/app/manage/api/trade-finder/route";
import { GET as tradesGet } from "@/app/manage/api/trades/route";
import logFixture from "@/test/fixtures/game-log.json";
import finderFixture from "@/test/fixtures/trade-finder.json";
import setupFixture from "@/test/fixtures/trade-setup.json";
import tradesFixture from "@/test/fixtures/trades.json";
import { RUNS, SUMMARY } from "@/test/analytics";
import { MEMBERS } from "@/test/members";
import { COMMISSIONER_SETUP } from "@/test/pending";
import { OPENED_SEARCH } from "@/test/runs";
import { member } from "@/test/viewers";
import { forwardControl } from "./control-backend";
import { parseRun } from "./opened-run";
import { parseTrades, parseTradeSetup } from "./trade";
import { parseFinder } from "./trade-finder";

const fetchMock = vi.fn<typeof fetch>();

function post(
  origin = "https://app.test",
  body: BodyInit = "csrf=test&action=lockable",
) {
  return new Request("https://app.test/manage/api/override", {
    method: "POST",
    body,
    headers: {
      origin,
      "content-type": "application/x-www-form-urlencoded",
      cookie: "unrelated=private; legends_session=a-b_C9",
    },
  });
}

describe("server-to-Worker controls", () => {
  beforeEach(() => {
    vi.stubEnv("HOME_URL", "https://worker.test/home");
    vi.stubGlobal("fetch", fetchMock);
    fetchMock.mockReset();
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  it("reads the viewer with only the session cookie", async () => {
    fetchMock.mockResolvedValue(
      Response.json({ status: "viewer", ...member, sub: "private" }),
    );
    const request = new Request("https://app.test/manage/api", {
      headers: {
        cookie:
          "analytics=private; legends_signin=s.n.1; legends_session=a-b_C9; manager_session=1.a.b",
      },
    });
    const response = await forwardControl(request, "/manage");
    expect(await response.json()).toEqual({ status: "viewer", ...member });
    const [url, options] = fetchMock.mock.calls[0];
    expect(String(url)).toBe("https://worker.test/manage");
    expect(options).toMatchObject({
      cache: "no-store",
      redirect: "manual",
      method: "GET",
    });
    const headers = new Headers(options?.headers);
    expect(headers.get("cookie")).toBe("legends_session=a-b_C9");
    expect(headers.get("accept")).toBe("application/json");
  });

  it("passes on open teams without extra fields", async () => {
    const team = { roster_id: 2, name: "Free Agency", manager: "sam" };
    fetchMock.mockResolvedValue(
      Response.json({ status: "teams", teams: [{ ...team, owner_id: "77" }] }),
    );

    const response = await ownerGet(
      new Request("https://app.test/manage/api/teams"),
      { params: Promise.resolve({ operation: "teams" }) },
    );

    expect(await response.json()).toEqual({ status: "teams", teams: [team] });
  });

  it("passes on members without extra fields", async () => {
    const document = { status: "members", ...MEMBERS };
    const [person] = MEMBERS.waiting;
    fetchMock.mockResolvedValue(
      Response.json({ ...document, waiting: [{ ...person, sub: "private" }] }),
    );

    const response = await ownerGet(
      new Request("https://app.test/manage/api/members"),
      { params: Promise.resolve({ operation: "members" }) },
    );

    expect(await response.json()).toEqual(document);
  });

  it.each([
    ["analytics", SUMMARY],
    ["runs", RUNS],
  ])("passes on %s without extra fields", async (operation, document) => {
    fetchMock.mockResolvedValue(
      Response.json({ status: operation, ...document, sub: "private" }),
    );

    const response = await ownerGet(
      new Request(`https://app.test/manage/api/${operation}`),
      { params: Promise.resolve({ operation }) },
    );

    expect(await response.json()).toEqual({ status: operation, ...document });
  });

  it("passes on a saved run in the shape the browser reads", async () => {
    fetchMock.mockResolvedValue(
      Response.json({ ...OPENED_SEARCH, league_id: "private" }),
    );

    const response = await ownerGet(
      new Request("https://app.test/manage/api/run?id=x"),
      { params: Promise.resolve({ operation: "run" }) },
    );
    const document = await response.json();

    expect(document).toEqual(
      JSON.parse(JSON.stringify(parseRun(OPENED_SEARCH))),
    );
    expect(document).not.toHaveProperty("league_id");
  });

  it("passes a refusal through with its status", async () => {
    const denied = { status: "denied", signed_in: false };
    fetchMock.mockResolvedValue(Response.json(denied, { status: 401 }));

    const response = await tradesGet(
      new Request("https://app.test/manage/api/trades"),
    );

    expect(response.status).toBe(401);
    expect(await response.json()).toEqual(denied);
  });

  it.each([
    ["teams", "?x=1", ""],
    ["members", "?x=1", ""],
    ["analytics", "?range=week&x=1", "?range=week"],
    [
      "runs",
      "?member=a%26b&tool=offer&page=2&x=1",
      "?member=a%26b&tool=offer&page=2",
    ],
    ["run", "?id=abc&x=1", "?id=abc"],
  ])("reads %s with only its own fields", async (operation, given, sent) => {
    fetchMock.mockResolvedValue(
      Response.json({ status: "denied", signed_in: true }, { status: 403 }),
    );

    const response = await ownerGet(
      new Request(`https://app.test/manage/api/${operation}${given}`),
      { params: Promise.resolve({ operation }) },
    );

    expect(response.status).toBe(403);
    expect(String(fetchMock.mock.calls[0][0])).toBe(
      `https://worker.test/manage/${operation}${sent}`,
    );
  });

  it.each(["login", "claim", "override", "constructor"])(
    "has nothing to read at %s",
    async (operation) => {
      const response = await ownerGet(
        new Request(`https://app.test/manage/api/${operation}`),
        { params: Promise.resolve({ operation }) },
      );

      expect(response.status).toBe(404);
      expect(fetchMock).not.toHaveBeenCalled();
    },
  );

  it.each(["claim", "members", "logout", "replan"])(
    "forwards the %s form",
    async (operation) => {
      fetchMock.mockResolvedValue(
        new Response(null, { status: 303, headers: { location: "/" } }),
      );

      const response = await ownerPost(post(), {
        params: Promise.resolve({ operation }),
      });

      expect(await response.json()).toEqual({ status: "saved" });
      expect(String(fetchMock.mock.calls[0][0])).toBe(
        `https://worker.test/manage/${operation}`,
      );
    },
  );

  it("forwards only the player id when reading a game log", async () => {
    fetchMock.mockResolvedValue(Response.json(logFixture));
    const response = await logGet(
      new Request("https://app.test/manage/api/game-log?player=a%26b&x=1"),
    );

    expect(await response.json()).toEqual(logFixture);
    expect(String(fetchMock.mock.calls[0][0])).toBe(
      "https://worker.test/manage/game-log?player=a%26b",
    );
  });

  it.each(["https://evil.test", "null", ""])(
    "rejects an untrusted browser origin before fetching: %s",
    async (origin) => {
      expect(
        (await forwardControl(post(origin), "/manage/override")).status,
      ).toBe(403);
      expect(fetchMock).not.toHaveBeenCalled();
    },
  );

  it("forwards only the person when reading offers", async () => {
    fetchMock.mockImplementation(async () => Response.json(tradesFixture));

    for (const query of ["?member=m1&league=x", ""])
      await tradesGet(
        new Request(`https://app.test/manage/api/trades${query}`),
      );

    expect(fetchMock.mock.calls.map(([url]) => String(url))).toEqual([
      "https://worker.test/manage/trades?member=m1",
      "https://worker.test/manage/trades",
    ]);
  });

  it("polls one search by its id and forwards nothing else", async () => {
    fetchMock.mockResolvedValue(Response.json(finderFixture));

    const response = await finderGet(
      new Request("https://app.test/manage/api/trade-finder?id=a%26b&league=x"),
    );

    expect(await response.json()).toEqual(parseFinder(finderFixture));
    expect(response.headers.get("cache-control")).toBe("no-store");
    const [url, options] = fetchMock.mock.calls[0];
    expect(String(url)).toBe(
      "https://worker.test/manage/trade-finder?id=a%26b",
    );
    expect(options?.method).toBe("GET");
  });

  it("returns the queued search when one is started", async () => {
    const queued = {
      ...finderFixture,
      state: "queued",
      result: null,
    };
    fetchMock.mockResolvedValue(Response.json(queued));

    const response = await ownerPost(
      post("https://app.test", "mode=finder&give=a"),
      { params: Promise.resolve({ operation: "trade" }) },
    );

    expect(await response.json()).toEqual(queued);
  });

  it("never forwards half a search", async () => {
    const job = structuredClone(finderFixture);
    job.result.offers[0].grades.pop();
    fetchMock.mockResolvedValue(Response.json(job));

    const response = await finderGet(
      new Request("https://app.test/manage/api/trade-finder?id=x"),
    );

    expect(response.status).toBe(502);
  });

  it("forwards same-origin forms and passes on the cleared session cookie", async () => {
    const cookie =
      "legends_session=; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=0";
    fetchMock.mockResolvedValue(
      new Response(null, {
        status: 303,
        headers: { location: "/", "set-cookie": cookie },
      }),
    );
    const response = await forwardControl(post(), "/manage/logout");
    expect(await response.json()).toEqual({ status: "saved" });
    expect(response.headers.get("set-cookie")).toBe(cookie);
    expect(response.headers.get("cache-control")).toBe("no-store");
    const [url, options] = fetchMock.mock.calls[0];
    expect(String(url)).toBe("https://worker.test/manage/logout");
    expect(new Headers(options?.headers).get("origin")).toBe(
      "https://worker.test",
    );
    expect(options?.body).toBe("csrf=test&action=lockable");
  });

  it("validates the public host when Next.js constructs an internal request URL", async () => {
    fetchMock.mockResolvedValue(Response.json({ status: "saved" }));
    const request = new Request("http://internal:3000/manage/api/override", {
      method: "POST",
      body: "csrf=proof",
      headers: {
        host: "app.test",
        "x-forwarded-host": "app.test",
        "x-forwarded-proto": "https",
        origin: "https://app.test",
        "content-type": "application/x-www-form-urlencoded",
      },
    });
    expect((await forwardControl(request, "/manage/override")).status).toBe(
      200,
    );
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("still rejects a different host behind a reverse proxy", async () => {
    const request = post("https://evil.test");
    request.headers.set("x-forwarded-host", "app.test");
    request.headers.set("x-forwarded-proto", "https");
    expect((await forwardControl(request, "/manage/override")).status).toBe(
      403,
    );
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("preserves a stale override status for the UI without retrying the write", async () => {
    fetchMock.mockResolvedValue(
      Response.json(
        { status: "message", title: "Decision changed" },
        { status: 409 },
      ),
    );
    const response = await forwardControl(post(), "/manage/override");
    expect(response.status).toBe(409);
    expect((await response.json()).title).toBe("Decision changed");
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it.each(["x".repeat(16_385), new Uint8Array([255])])(
    "rejects oversized or invalid UTF-8 form streams",
    async (body) => {
      expect(
        (
          await forwardControl(
            post("https://app.test", body),
            "/manage/override",
          )
        ).status,
      ).toBe(400);
      expect(fetchMock).not.toHaveBeenCalled();
    },
  );

  it("never follows unexpected upstream redirects or returns upstream HTML", async () => {
    fetchMock.mockResolvedValue(
      new Response(null, {
        status: 303,
        headers: { location: "https://evil.test" },
      }),
    );
    expect((await forwardControl(post(), "/manage/override")).status).toBe(502);
    fetchMock.mockResolvedValue(new Response("<html>Login</html>"));
    expect((await forwardControl(post(), "/manage/override")).status).toBe(502);
  });

  it("rejects unknown owner endpoints and unavailable configuration", async () => {
    expect(
      (
        await ownerPost(post(), {
          params: Promise.resolve({ operation: "delete" }),
        })
      ).status,
    ).toBe(404);
    vi.stubEnv("HOME_URL", "https://user:password@worker.test/home");
    expect((await forwardControl(post(), "/manage/override")).status).toBe(502);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it.each([
    [
      leagueGet,
      "/manage/league-trades",
      { status: "league_trades", state: "queued", result: null },
      {},
    ],
    [setupGet, "/manage/trade-setup", setupFixture, { you: 6 }],
    [
      tradesGet,
      "/manage/trades",
      tradesFixture,
      { analyses: parseTrades(tradesFixture).analyses },
    ],
  ])("reads trade documents: %#", async (get, path, document, added) => {
    fetchMock.mockResolvedValue(Response.json(document));

    const response = await get(
      new Request("https://app.test/manage/api/trades", {
        headers: { cookie: "other=private; legends_session=a-b_C9" },
      }),
    );

    expect(await response.json()).toEqual({ ...document, ...added });
    const [url, options] = fetchMock.mock.calls[0];
    expect(String(url)).toBe(`https://worker.test${path}`);
    expect(new Headers(options?.headers).get("cookie")).toBe(
      "legends_session=a-b_C9",
    );
  });

  it("hides a trade document that does not parse", async () => {
    fetchMock.mockResolvedValue(
      Response.json({ status: "trades", analyses: [{ id: "x" }] }),
    );

    expect(
      (await tradesGet(new Request("https://app.test/manage/api/trades")))
        .status,
    ).toBe(502);
  });

  it("forwards a trade form", async () => {
    fetchMock.mockResolvedValue(Response.json(tradesFixture));

    const response = await ownerPost(post(), {
      params: Promise.resolve({ operation: "trade" }),
    });

    expect(response.status).toBe(200);
    expect(String(fetchMock.mock.calls[0][0])).toBe(
      "https://worker.test/manage/trade",
    );
  });

  it("forwards a pending trade and passes on only the new list", async () => {
    const { pending } = COMMISSIONER_SETUP;
    fetchMock.mockImplementation(async () =>
      Response.json({ status: "pending_trades", pending, sub: "private" }),
    );
    const remove = (origin: string) =>
      ownerPost(post(origin, "action=delete&id=swap"), {
        params: Promise.resolve({ operation: "pending-trades" }),
      });

    const response = await remove("https://app.test");

    expect(await response.json()).toEqual({
      status: "pending_trades",
      pending: parseTradeSetup(COMMISSIONER_SETUP).pending,
    });
    const [url, options] = fetchMock.mock.calls[0];
    expect(String(url)).toBe("https://worker.test/manage/pending-trades");
    expect(options?.body).toBe("action=delete&id=swap");
    expect((await remove("https://other.test")).status).toBe(403);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("forwards a mark and passes on only the marks left", async () => {
    const params = Promise.resolve({ operation: "untouchables" });
    fetchMock.mockResolvedValue(
      Response.json({
        status: "untouchables",
        players: ["a"],
        member_id: "private",
      }),
    );

    const response = await ownerPost(
      post("https://app.test", "player=a&untouchable=true"),
      { params },
    );

    expect(await response.json()).toEqual({
      status: "untouchables",
      players: ["a"],
    });
    const [url, options] = fetchMock.mock.calls[0];
    expect(String(url)).toBe("https://worker.test/manage/untouchables");
    expect(options?.body).toBe("player=a&untouchable=true");
    expect(
      (await ownerPost(post("https://evil.test"), { params })).status,
    ).toBe(403);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it.each(["trades", "trade-setup", "login"])(
    "does not accept a write to %s",
    async (operation) => {
      const response = await ownerPost(post(), {
        params: Promise.resolve({ operation }),
      });

      expect(response.status).toBe(404);
      expect(fetchMock).not.toHaveBeenCalled();
    },
  );
});
