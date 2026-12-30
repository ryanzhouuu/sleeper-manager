import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import setupFixture from "@/test/fixtures/trade-setup.json";
import { COMMISSIONER_SETUP, SWAP } from "@/test/pending";
import finderFixture from "@/test/fixtures/trade-finder.json";
import logFixture from "@/test/fixtures/game-log.json";
import tradesFixture from "@/test/fixtures/trades.json";
import {
  fetchFinder,
  fetchGameLog,
  fetchSetup,
  leagueTrades,
  deletePendingTrade,
  savePendingTrade,
  saveUntouchable,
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

function denied(signed_in: boolean): Response {
  return Response.json(
    { status: "denied", signed_in },
    { status: signed_in ? 403 : 401 },
  );
}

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

  it("asks for one person's offers", async () => {
    fetchMock.mockResolvedValue(Response.json(tradesFixture));

    await fetchTrades("m1");
    await fetchTrades("");

    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      "/manage/api/trades?member=m1",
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

  it("says when the session ended or the account lost access", async () => {
    fetchMock
      .mockResolvedValueOnce(denied(false))
      .mockResolvedValueOnce(denied(true));

    expect(await fetchSetup()).toEqual({
      status: "error",
      message: "Your session ended. Sign in again.",
      ended: true,
    });
    expect(await fetchTrades()).toEqual({
      status: "error",
      message: "Your account cannot do this.",
      refused: true,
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

describe("saveUntouchable", () => {
  it("posts one mark and returns every mark left", async () => {
    fetchMock.mockResolvedValueOnce(
      Response.json({ status: "untouchables", players: ["a", "b"] }),
    );

    expect(await saveUntouchable("a", true)).toEqual({
      status: "ok",
      data: ["a", "b"],
    });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/manage/api/untouchables");
    expect(String(init.body)).toBe("player=a&untouchable=true");
  });

  it("explains a mark that was not saved", async () => {
    fetchMock.mockResolvedValueOnce(
      Response.json(
        { status: "message", title: "Untouchables not saved", message: "Why." },
        { status: 409 },
      ),
    );

    expect(await saveUntouchable("a", false)).toEqual({
      status: "error",
      message: "Untouchables not saved. Why.",
    });
  });
});

describe("entering pending trades", () => {
  const { pending } = COMMISSIONER_SETUP;
  const { sides } = SWAP;

  it("saves a new trade or a change to one", async () => {
    fetchMock.mockImplementation(async () =>
      Response.json({ status: "pending_trades", pending }),
    );

    expect(await savePendingTrade({ week: 11, sides })).toEqual({
      status: "ok",
      data: parseTradeSetup(COMMISSIONER_SETUP).pending,
    });
    await savePendingTrade({ id: "swap", week: 12, sides });

    const [[url, added], [, changed]] = fetchMock.mock.calls;
    expect(url).toBe("/manage/api/pending-trades");
    const fields = {
      action: "save",
      process_week: "11",
      sides: JSON.stringify(sides),
    };
    expect(Object.fromEntries(added.body)).toEqual(fields);
    expect(Object.fromEntries(changed.body)).toEqual({
      ...fields,
      id: "swap",
      process_week: "12",
    });
  });

  it("deletes one by id and explains a refusal", async () => {
    fetchMock.mockResolvedValueOnce(
      Response.json(
        {
          status: "message",
          title: "Pending trades not saved",
          message: "Try again shortly.",
        },
        { status: 503 },
      ),
    );

    expect(await deletePendingTrade("swap")).toEqual({
      status: "error",
      message: "Pending trades not saved. Try again shortly.",
    });
    const [, { body }] = fetchMock.mock.calls[0];
    expect(Object.fromEntries(body)).toEqual({ action: "delete", id: "swap" });
  });
});

describe("submitTrade", () => {
  it("posts the draft from the signed-in team", async () => {
    fetchMock.mockResolvedValueOnce(Response.json(tradesFixture));

    expect(await submitTrade(DRAFT, true)).toMatchObject({ status: "ok" });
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
      pending: "true",
    });
  });

  it("names the first team only when it is someone else's", async () => {
    fetchMock.mockResolvedValueOnce(Response.json(tradesFixture));

    await submitTrade({ ...DRAFT, my_roster_id: 4 }, false);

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

  it("stops when the session ends", async () => {
    vi.useFakeTimers();
    fetchMock.mockImplementation(async () => denied(false));
    const update = vi.fn();
    watchTrades(fetchTrades, update, fakePage().page);

    await vi.advanceTimersByTimeAsync(POLL_MS * 5);

    expect(update).toHaveBeenCalledOnce();
    expect(update.mock.calls[0][0]).toMatchObject({ ended: true });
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

  it("says when this account cannot search", async () => {
    fetchMock.mockImplementation(async () => denied(true));
    const refused = {
      status: "error",
      message: "Trade Finder is off for your account.",
      refused: true,
    };

    expect(await startFinder(search)).toEqual(refused);
    expect(await fetchFinder(queued.id)).toEqual(refused);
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

  it.each([true, false])(
    "stops following a search it may not read (signed in: %s)",
    async (signedIn) => {
      vi.useFakeTimers();
      fetchMock.mockImplementation(async () => denied(signedIn));
      const update = vi.fn();
      watchFinder(queued.id, update, visible);

      await vi.advanceTimersByTimeAsync(POLL_MS * 5);

      expect(update).toHaveBeenCalledOnce();
    },
  );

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
