import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { submitOverride } from "@/lib/control-client";
import { commissioner } from "@/test/viewers";
import { OverrideControl } from "./override-control";

afterEach(() => vi.unstubAllGlobals());

const VIEWER = { status: "viewer", ...commissioner };
const GAME = { playerId: "p3", gameId: "g4", version: 3 };

describe("OverrideControl", () => {
  it("offers both tipoff answers", () => {
    const html = renderToStaticMarkup(<OverrideControl {...GAME} />);

    expect(html).toContain("Was starting at tipoff");
    expect(html).toContain("Was benched at tipoff");
  });
});

describe("submitOverride", () => {
  it.each([
    [{ status: "viewer", signed_in: false }],
    [{ status: "denied", signed_in: false }],
  ])("says when the session ended: %#", async (document) => {
    const fetchMock = vi.fn(async () => Response.json(document));
    vi.stubGlobal("fetch", fetchMock);

    expect(await submitOverride({ ...GAME, action: "lockable" })).toEqual({
      status: "error",
      message: "Your session ended. Sign in again.",
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("posts the answer with the session proof", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(Response.json(VIEWER))
      .mockResolvedValueOnce(Response.json({ status: "saved" }));
    vi.stubGlobal("fetch", fetchMock);

    expect(await submitOverride({ ...GAME, action: "not_lockable" })).toEqual({
      status: "saved",
    });
    const [url, init] = fetchMock.mock.calls[1];
    expect(url).toBe("/manage/api/override");
    expect(Object.fromEntries(init.body as URLSearchParams)).toEqual({
      csrf: "proof",
      player_id: "p3",
      game_id: "g4",
      version: "3",
      action: "not_lockable",
    });
  });

  it("says when the session ends before the answer arrives", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValueOnce(Response.json(VIEWER))
        .mockResolvedValueOnce(
          Response.json(
            { status: "denied", signed_in: false },
            { status: 401 },
          ),
        ),
    );

    expect(await submitOverride({ ...GAME, action: "lockable" })).toEqual({
      status: "error",
      message: "Your session ended. Sign in again.",
    });
  });

  it("reports a rejected answer", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValueOnce(Response.json(VIEWER))
        .mockResolvedValueOnce(
          Response.json(
            { status: "message", title: "Game changed" },
            { status: 409 },
          ),
        ),
    );

    expect(await submitOverride({ ...GAME, action: "lockable" })).toEqual({
      status: "error",
      message: "Game changed",
    });
  });
});
