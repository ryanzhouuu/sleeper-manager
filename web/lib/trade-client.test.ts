import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import setupFixture from "@/test/fixtures/trade-setup.json";
import finderFixture from "@/test/fixtures/trade-finder.json";
import logFixture from "@/test/fixtures/game-log.json";
import tradesFixture from "@/test/fixtures/trades.json";
import {
  fetchFinder,
  fetchGameLog,
  fetchSetup,
  leagueTrades,
  fetchTrades,
  POLL_MS,
  startFinder,
  submitTrade,
  watchFinder,
  watchTrades,
} from "./trade-client";
import { emptyFinder } from "./finder-draft";
import { parseTrades, parseTradeSetup, type TradeDraft } from "./trade";

const DRAFT: TradeDraft = {
  their_roster_id: 3,
  give: ["a", "b"],
  get: ["x"],
  my_drops: [],
  their_drops: ["y"],
  returns: { x: "2027-01-09", a: "2027-01-02" },
  start_week: 11,
};
const fetchMock = vi.fn();

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("reads", () => {
  it("returns parsed rosters and analyses", async () => {
    fetchMock
      .mockResolvedValueOnce(Response.json(setupFixture))
      .mockResolvedValueOnce(Response.json(tradesFixture));

    expect(await fetchSetup()).toMatchObject({ status: "ok" });
    expect(await fetchTrades()).toMatchObject({ status: "ok" });
    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      "/manage/api/trade-setup",
      "/manage/api/trades",
    ]);
  });

  it("asks for one player's games", async () => {
    fetchMock.mockResolvedValue(Response.json(logFixture));

    expect(await fetchGameLog("1308")).toEqual({
      status: "ok",
      data: logFixture,
    });
    expect(fetchMock.mock.calls[0][0]).toBe("/manage/api/game-log?player=1308");
  });

  it("treats a sign-in request from an older server as unreachable", async () => {
    fetchMock.mockResolvedValue(
      Response.json({ status: "login", rejected: false }, { status: 403 }),
    );

    expect(await fetchSetup()).toEqual({
      status: "error",
      message: "Could not reach your league.",
    });
  });

  it("reports an unavailable league and a dropped connection", async () => {
    fetchMock
      .mockResolvedValueOnce(
        Response.json(
          { status: "message", title: "League unavailable", message: "Later." },
          { status: 503 },
        ),
      )
      .mockRejectedValueOnce(new TypeError("offline"));

    expect(await fetchSetup()).toEqual({
      status: "error",
      message: "League unavailable. Later.",
    });
    expect(await fetchTrades()).toEqual({
      status: "error",
      message: "Could not reach your league.",
    });
  });
});

describe("submitTrade", () => {
  it("posts the draft without asking for a session", async () => {
    fetchMock.mockResolvedValueOnce(Response.json(tradesFixture));

    expect(await submitTrade(DRAFT)).toMatchObject({ status: "ok" });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/manage/api/trade");
    expect(Object.fromEntries(init.body as URLSearchParams)).toEqual({
      their_roster_id: "3",
      give: "a,b",
      get: "x",
      my_drops: "",
      their_drops: "y",
      returns: "x:2027-01-09,a:2027-01-02",
      start_week: "11",
    });
  });

  it("names the first team only when it is not the owner's", async () => {
    fetchMock.mockResolvedValueOnce(Response.json(tradesFixture));

    await submitTrade({ ...DRAFT, my_roster_id: 4 });

    const body = fetchMock.mock.calls[0][1].body as URLSearchParams;
    expect(body.get("my_roster_id")).toBe("4");
  });
});

describe("watchTrades", () => {
  const running = parseTrades(tradesFixture);
  const done = { analyses: running.analyses.slice(1) };

  function fakePage() {
    const page = Object.assign(new EventTarget(), { hidden: false });
    return {
      page,
      show(hidden: boolean) {
        page.hidden = hidden;
        page.dispatchEvent(new Event("visibilitychange"));
      },
    };
  }

  it("stops once nothing is unfinished", async () => {
    vi.useFakeTimers();
    const load = vi
      .fn()
      .mockResolvedValueOnce({ status: "ok", data: running })
      .mockResolvedValueOnce({ status: "ok", data: done });
    const update = vi.fn();
    watchTrades(load, update, fakePage().page);

    await vi.advanceTimersByTimeAsync(POLL_MS * 5);

    expect(load).toHaveBeenCalledTimes(2);
    expect(update).toHaveBeenLastCalledWith({ status: "ok", data: done });
  });

  it("checks every second for ten seconds, then every three", async () => {
    vi.useFakeTimers();
    const load = vi.fn().mockResolvedValue({ status: "ok", data: running });
    const stop = watchTrades(load, vi.fn(), fakePage().page);

    await vi.advanceTimersByTimeAsync(10_000);
    expect(load).toHaveBeenCalledTimes(10);
    await vi.advanceTimersByTimeAsync(9_000);
    expect(load).toHaveBeenCalledTimes(13);
    stop();
  });

  it("pauses while the tab is hidden and resumes when it returns", async () => {
    vi.useFakeTimers();
    const load = vi.fn().mockResolvedValue({ status: "ok", data: running });
    const { page, show } = fakePage();
    const stop = watchTrades(load, vi.fn(), page);

    show(true);
    await vi.advanceTimersByTimeAsync(POLL_MS * 5);
    expect(load).not.toHaveBeenCalled();

    show(false);
    await vi.advanceTimersByTimeAsync(0);
    expect(load).toHaveBeenCalledTimes(1);

    stop();
    await vi.advanceTimersByTimeAsync(POLL_MS * 5);
    expect(load).toHaveBeenCalledTimes(1);
  });

  it("keeps trying after a failed read", async () => {
    vi.useFakeTimers();
    const load = vi
      .fn()
      .mockResolvedValueOnce({ status: "error", message: "offline" })
      .mockResolvedValueOnce({ status: "ok", data: done });
    watchTrades(load, vi.fn(), fakePage().page);

    await vi.advanceTimersByTimeAsync(POLL_MS * 5);

    expect(load).toHaveBeenCalledTimes(2);
  });
});

it("queues one league report and polls by GET", async () => {
  const queued = { status: "league_trades", state: "queued", result: null };
  fetchMock
    .mockResolvedValueOnce(Response.json(queued))
    .mockResolvedValueOnce(Response.json(queued));
  expect(await leagueTrades(true)).toEqual({ status: "ok", data: queued });
  expect(await leagueTrades(false)).toEqual({ status: "ok", data: queued });
  expect(Object.fromEntries(fetchMock.mock.calls[0][1].body)).toEqual({
    mode: "league_values",
  });
  expect(fetchMock.mock.calls[1]).toMatchObject([
    "/manage/api/league-trades",
    { method: "GET" },
  ]);
});

describe("trade searches", () => {
  const queued = { ...finderFixture, state: "queued", result: null };
  const search = {
    ...emptyFinder(parseTradeSetup(setupFixture)),
    give: ["a"],
  };
  const visible = {
    hidden: false,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  } as never;

  it("starts once by form and then reads by id", async () => {
    fetchMock
      .mockResolvedValueOnce(Response.json(queued))
      .mockResolvedValueOnce(Response.json(queued));

    expect(await startFinder(search)).toEqual({ status: "ok", data: queued });
    expect(await fetchFinder(queued.id)).toEqual({
      status: "ok",
      data: queued,
    });

    const [start, read] = fetchMock.mock.calls;
    expect(start).toMatchObject(["/manage/api/trade", { method: "POST" }]);
    expect(start[1].body.get("mode")).toBe("finder");
    expect(read).toMatchObject([
      `/manage/api/trade-finder?id=${queued.id}`,
      { method: "GET" },
    ]);
  });

  it("asks for the owner key when the search is refused", async () => {
    fetchMock.mockImplementation(async () =>
      Response.json({ status: "login", rejected: false }, { status: 403 }),
    );

    expect(await startFinder(search)).toEqual({
      status: "locked",
      rejected: false,
    });
    expect(await fetchFinder(queued.id)).toEqual({
      status: "locked",
      rejected: false,
    });
  });

  it("signs in with the key before starting the search", async () => {
    fetchMock
      .mockResolvedValueOnce(Response.json({ status: "saved" }))
      .mockResolvedValueOnce(Response.json(queued));

    expect(await startFinder(search, "key")).toEqual({
      status: "ok",
      data: queued,
    });

    const [login, start] = fetchMock.mock.calls;
    expect(login[0]).toBe("/manage/api/login");
    expect(login[1].body.toString()).toBe("password=key");
    expect(start[0]).toBe("/manage/api/trade");
    expect(start[1].body.has("password")).toBe(false);
  });

  it("starts nothing when the key is wrong or cannot be checked", async () => {
    fetchMock
      .mockResolvedValueOnce(
        Response.json({ status: "login", rejected: true }, { status: 403 }),
      )
      .mockResolvedValueOnce(
        Response.json({
          status: "message",
          title: "Owner controls unavailable",
        }),
      );

    expect(await startFinder(search, "bad")).toEqual({
      status: "locked",
      rejected: true,
    });
    expect(await startFinder(search, "key")).toEqual({
      status: "error",
      message: "Owner controls unavailable",
    });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("passes on a refusal in the Worker's words", async () => {
    fetchMock.mockResolvedValue(
      Response.json({
        status: "message",
        title: "Trade not analyzed",
        message: "Trade Finder is unavailable.",
      }),
    );

    expect(await fetchFinder("x")).toEqual({
      status: "error",
      message: "Trade not analyzed. Trade Finder is unavailable.",
    });
  });

  it("resumes the same search after a network problem and stops when done", async () => {
    vi.useFakeTimers();
    fetchMock
      .mockResolvedValueOnce(Response.json(queued))
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce(Response.json(finderFixture));
    const update = vi.fn();
    watchFinder(queued.id, update, visible);

    await vi.advanceTimersByTimeAsync(POLL_MS * 5);

    expect(update.mock.calls.map(([loaded]) => loaded.status)).toEqual([
      "ok",
      "error",
      "ok",
    ]);
    expect(new Set(fetchMock.mock.calls.map(([url]) => url)).size).toBe(1);
  });

  it("stops following when the owner's session ends", async () => {
    vi.useFakeTimers();
    fetchMock.mockImplementation(async () =>
      Response.json({ status: "login", rejected: false }, { status: 403 }),
    );
    const update = vi.fn();
    watchFinder(queued.id, update, visible);

    await vi.advanceTimersByTimeAsync(POLL_MS * 5);

    expect(update).toHaveBeenCalledExactlyOnceWith({
      status: "locked",
      rejected: false,
    });
  });

  it("reports nothing after it is stopped", async () => {
    vi.useFakeTimers();
    fetchMock.mockImplementation(async () => Response.json(queued));
    const update = vi.fn();
    const stop = watchFinder(queued.id, update, visible);

    await vi.advanceTimersByTimeAsync(1000);
    stop();
    await vi.advanceTimersByTimeAsync(POLL_MS * 5);

    expect(update).toHaveBeenCalledTimes(1);
  });
});
