import { describe, expect, it } from "vitest";
import { member, newcomer, commissioner } from "@/test/viewers";
import { canOpen, PAGES, parseViewer, type Viewer } from "./viewer";

const SIGNED_OUT = { signed_in: false } as const;

function opened(viewer: Viewer): string[] {
  return PAGES.filter((page) => canOpen(viewer, page));
}

describe("canOpen", () => {
  it("opens every page to the commissioner and only trades to members", () => {
    expect(opened(commissioner)).toEqual([
      "/trade",
      "/dashboard",
      "/members",
      "/analytics",
    ]);
    expect(opened(member)).toEqual(["/trade"]);
    expect(opened({ ...member, finder: true })).toEqual(["/trade"]);
  });

  it("opens nothing without approval", () => {
    expect(opened(SIGNED_OUT)).toEqual([]);
    for (const member_status of [
      "new",
      "pending",
      "declined",
      "removed",
    ] as const)
      expect(opened({ ...newcomer, member_status })).toEqual([]);
  });
});

describe("parseViewer", () => {
  it("reads signed-in and signed-out viewers and drops everything else", () => {
    const { signed_in, ...rest } = commissioner;
    expect(
      parseViewer({ status: "viewer", signed_in, ...rest, sub: "private" }),
    ).toEqual(commissioner);
    expect(
      parseViewer({
        status: "viewer",
        signed_in: false,
        name: null,
        finder: false,
      }),
    ).toEqual(SIGNED_OUT);
  });

  it.each([
    null,
    {},
    { status: "session", signed_in: false },
    { status: "viewer" },
    { status: "viewer", ...member, csrf: null },
    { status: "viewer", ...member, role: "owner" },
    { status: "viewer", ...member, member_status: "gone" },
    { status: "viewer", ...member, finder: "yes" },
    { status: "viewer", ...member, waiting: "2" },
  ])("rejects an unusable document: %#", (value) => {
    expect(() => parseViewer(value)).toThrow();
  });
});
