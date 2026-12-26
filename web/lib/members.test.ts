import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { member } from "@/test/viewers";
import { claimTeam, fetchTeams, parseTeams } from "./members";

const fetchMock = vi.fn<typeof fetch>();
const TEAMS = [
  { roster_id: 3, name: "geeg", manager: "someone" },
  { roster_id: 7, name: "bigdeeber", manager: "bigdeeber" },
];

describe("claiming", () => {
  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
    fetchMock.mockReset();
  });
  afterEach(() => vi.unstubAllGlobals());

  it("lists the open teams", async () => {
    fetchMock.mockResolvedValue(
      Response.json({ status: "teams", teams: TEAMS, extra: 1 }),
    );

    expect(await fetchTeams()).toEqual({ status: "ok", data: TEAMS });
    expect(fetchMock.mock.calls[0][0]).toBe("/manage/api/teams");
  });

  it.each([{ teams: null }, { teams: [{ roster_id: "3" }] }])(
    "rejects unusable teams: %#",
    (rest) => {
      expect(() => parseTeams({ status: "teams", ...rest })).toThrow();
    },
  );

  it("passes on why the list is missing", async () => {
    fetchMock.mockResolvedValue(
      Response.json(
        {
          status: "message",
          title: "League unavailable",
          message: "Sleeper did not answer. Try again shortly.",
        },
        { status: 503 },
      ),
    );

    expect(await fetchTeams()).toEqual({
      status: "error",
      message: "League unavailable. Sleeper did not answer. Try again shortly.",
    });
  });

  it("claims with a fresh proof", async () => {
    fetchMock
      .mockResolvedValueOnce(Response.json({ status: "viewer", ...member }))
      .mockResolvedValueOnce(Response.json({ status: "saved" }));

    expect(await claimTeam(7)).toEqual({ status: "ok", data: null });
    const [url, init] = fetchMock.mock.calls[1];
    expect(url).toBe("/manage/api/claim");
    expect(Object.fromEntries(init?.body as URLSearchParams)).toEqual({
      csrf: "proof",
      roster_id: "7",
    });
  });

  it("reports a taken team and an ended session", async () => {
    fetchMock
      .mockResolvedValueOnce(Response.json({ status: "viewer", ...member }))
      .mockResolvedValueOnce(
        Response.json(
          {
            status: "message",
            title: "Team unavailable",
            message: "That team is not available.",
          },
          { status: 409 },
        ),
      )
      .mockResolvedValueOnce(
        Response.json({ status: "viewer", signed_in: false }),
      )
      .mockRejectedValueOnce(new Error("offline"));

    expect(await claimTeam(7)).toEqual({
      status: "error",
      message: "Team unavailable. That team is not available.",
    });
    expect(await claimTeam(7)).toEqual({
      status: "error",
      message: "Your session ended. Sign in again.",
      ended: true,
    });
    expect(await claimTeam(7)).toMatchObject({ status: "error" });
  });
});
