import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { member } from "@/test/viewers";
import { MEMBERS } from "@/test/members";
import {
  changeMember,
  claimTeam,
  fetchMembers,
  fetchTeams,
  parseMembers,
  parseTeams,
  type MemberChange,
} from "./members";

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

describe("managing members", () => {
  const document = { status: "members", ...MEMBERS };

  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
    fetchMock.mockReset();
  });
  afterEach(() => vi.unstubAllGlobals());

  it("lists people, and keeps working while open teams are unknown", async () => {
    fetchMock.mockResolvedValue(
      Response.json({ ...document, open: null, extra: 1 }),
    );

    expect(await fetchMembers()).toEqual({
      status: "ok",
      data: { ...MEMBERS, open: null },
    });
    expect(fetchMock.mock.calls[0][0]).toBe("/manage/api/members");
  });

  it.each([
    { waiting: null },
    { joined: [{ ...MEMBERS.joined[0], finder: "yes" }] },
    { joined: [{ ...MEMBERS.joined[0], sleeper: { username: "owner" } }] },
    { waiting: [{ ...MEMBERS.waiting[0], claimed_at: null }] },
    { open: "all" },
  ])("rejects unusable members: %#", (damage) => {
    expect(() => parseMembers({ ...document, ...damage })).toThrow();
  });

  it.each<[MemberChange, Record<string, string>]>([
    [
      { action: "approve", id: "w1", claimed_at: "then" },
      { action: "approve", id: "w1", claimed_at: "then" },
    ],
    [
      { action: "remove", id: "m1" },
      { action: "remove", id: "m1" },
    ],
    [
      { action: "finder", id: "m1", allowed: false },
      { action: "finder", id: "m1", allowed: "false" },
    ],
  ])("sends a change with a fresh proof: %#", async (change, fields) => {
    fetchMock
      .mockResolvedValueOnce(Response.json({ status: "viewer", ...member }))
      .mockResolvedValueOnce(Response.json(document));

    expect(await changeMember(change)).toEqual({ status: "ok", data: MEMBERS });
    const [url, init] = fetchMock.mock.calls[1];
    expect(url).toBe("/manage/api/members");
    expect(Object.fromEntries(init?.body as URLSearchParams)).toEqual({
      csrf: "proof",
      ...fields,
    });
  });
});
