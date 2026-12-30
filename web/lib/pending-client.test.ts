import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { COMMISSIONER_SETUP, SWAP } from "@/test/pending";
import { parseTradeSetup } from "./trade";
import { deletePendingTrade, savePendingTrade } from "./trade-client";

const fetchMock = vi.fn();

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => vi.unstubAllGlobals());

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
