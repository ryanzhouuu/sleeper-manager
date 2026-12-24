import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import setupFixture from "@/test/fixtures/trade-setup.json";
import tradesFixture from "@/test/fixtures/trades.json";
import {
  fetchSetup,
  leagueTrades,
  fetchTrades,
  POLL_MS,
  signIn,
  submitTrade,
  watchTrades,
} from "./trade-client";
import { parseTrades, type TradeDraft } from "./trade";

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

  it("asks for the access key when signed out", async () => {
    fetchMock.mockResolvedValue(
      Response.json({ status: "login", rejected: false }, { status: 403 }),
    );

    expect(await fetchSetup()).toEqual({ status: "login" });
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
  it("posts the draft with the session proof", async () => {
    fetchMock
      .mockResolvedValueOnce(
        Response.json({ status: "session", signed_in: true, csrf: "proof" }),
      )
      .mockResolvedValueOnce(Response.json(tradesFixture));

    expect(await submitTrade(DRAFT)).toMatchObject({ status: "ok" });
    const [url, init] = fetchMock.mock.calls[1];
    expect(url).toBe("/manage/api/trade");
    expect(Object.fromEntries(init.body as URLSearchParams)).toEqual({
      csrf: "proof",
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
    fetchMock
      .mockResolvedValueOnce(
        Response.json({ status: "session", signed_in: true, csrf: "proof" }),
      )
      .mockResolvedValueOnce(Response.json(tradesFixture));

    await submitTrade({ ...DRAFT, my_roster_id: 4 });

    const body = fetchMock.mock.calls[1][1].body as URLSearchParams;
    expect(body.get("my_roster_id")).toBe("4");
  });

  it("does not post without a session", async () => {
    fetchMock.mockResolvedValue(
      Response.json({ status: "session", signed_in: false, csrf: null }),
    );

    expect(await submitTrade(DRAFT)).toEqual({ status: "login" });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});

describe("signIn", () => {
  it.each([
    [{ status: "saved" }, "ok"],
    [{ status: "login", rejected: true }, "rejected"],
    [{ status: "message", title: "Request rejected" }, "error"],
  ])("maps %j", async (document, status) => {
    fetchMock.mockResolvedValue(Response.json(document));

    expect((await signIn("key")).status).toBe(status);
    expect(fetchMock.mock.calls[0][0]).toBe("/manage/api/login");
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

  it("keeps trying after a failed read but stops when signed out", async () => {
    vi.useFakeTimers();
    const load = vi
      .fn()
      .mockResolvedValueOnce({ status: "error", message: "offline" })
      .mockResolvedValueOnce({ status: "login" });
    watchTrades(load, vi.fn(), fakePage().page);

    await vi.advanceTimersByTimeAsync(POLL_MS * 5);

    expect(load).toHaveBeenCalledTimes(2);
  });
});

it("queues one league report with CSRF and polls by GET", async () => {
  const queued = { status: "league_trades", state: "queued", result: null };
  fetchMock
    .mockResolvedValueOnce(
      Response.json({ status: "session", signed_in: true, csrf: "proof" }),
    )
    .mockResolvedValueOnce(Response.json(queued))
    .mockResolvedValueOnce(Response.json(queued));
  expect(await leagueTrades(true)).toEqual({ status: "ok", data: queued });
  expect(await leagueTrades(false)).toEqual({ status: "ok", data: queued });
  expect(Object.fromEntries(fetchMock.mock.calls[1][1].body)).toEqual({
    csrf: "proof",
    mode: "league_values",
  });
  expect(fetchMock.mock.calls[2]).toMatchObject([
    "/manage/api/league-trades",
    { method: "GET" },
  ]);
});

it("stops a league refresh if the session has expired", async () => {
  fetchMock.mockResolvedValueOnce(
    Response.json({ status: "login", rejected: false }, { status: 403 }),
  );
  expect(await leagueTrades(true)).toEqual({ status: "login" });
  expect(fetchMock).toHaveBeenCalledTimes(1);
});
