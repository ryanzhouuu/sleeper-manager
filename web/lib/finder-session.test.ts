import { describe, expect, it } from "vitest";
import finderFixture from "@/test/fixtures/trade-finder.json";
import setupFixture from "@/test/fixtures/trade-setup.json";
import { emptyFinder } from "./finder-draft";
import {
  EMPTY_SESSION,
  isSearching,
  openedSession,
  withDraft,
  withMarks,
  withPoll,
  withSearch,
  withStarted,
} from "./finder-session";
import { parseTradeSetup } from "./trade";
import { parseFinder } from "./trade-finder";

const done = parseFinder(finderFixture);
const queued = { ...done, state: "queued", result: null } as const;
const draft = { ...emptyFinder(parseTradeSetup(setupFixture)), give: ["a"] };
const started = withStarted(withSearch(EMPTY_SESSION, draft), {
  status: "ok",
  data: queued,
});

describe("a search session", () => {
  it("follows the job it started until it finishes", () => {
    expect(isSearching(withSearch(EMPTY_SESSION, draft))).toBe(true);
    expect(started.searched).toEqual(draft);
    expect(isSearching(started)).toBe(true);

    const finished = withPoll(started, queued.id, { status: "ok", data: done });

    expect(isSearching(finished)).toBe(false);
    expect(finished.job?.result).toBe(done.result);
  });

  it("ignores an answer for another job", () => {
    const other = withPoll(started, "0".repeat(32), {
      status: "ok",
      data: done,
    });

    expect(other).toBe(started);
  });

  it("keeps following the same job through a network problem", () => {
    const offline = withPoll(started, queued.id, {
      status: "error",
      message: "Could not reach your league.",
    });

    expect(offline.job?.id).toBe(queued.id);
    expect(isSearching(offline)).toBe(true);
    expect(offline.message).toContain("Could not reach");
    expect(
      withPoll(offline, queued.id, { status: "ok", data: queued }).message,
    ).toBeNull();
  });

  it("keeps earlier results when a new search cannot start", () => {
    const finished = withPoll(started, queued.id, { status: "ok", data: done });
    const other = { ...draft, favor_recent: true };
    const failed = withStarted(withSearch(finished, other), {
      status: "error",
      message: "Trade not analyzed.",
    });

    expect(failed).toMatchObject({
      starting: null,
      message: "Trade not analyzed.",
      draft: other,
      searched: draft,
    });
    expect(failed.job).toBe(finished.job);
    expect(isSearching(failed)).toBe(false);
  });

  it("forgets a running search once this person cannot read it", () => {
    const refusal = {
      status: "error",
      message: "Trade Finder is off for your account.",
    } as const;

    for (const reason of [{ refused: true }, { ended: true }] as const) {
      const stopped = withPoll(started, queued.id, { ...refusal, ...reason });

      expect(stopped).toMatchObject({ draft, message: refusal.message });
      expect(isSearching(stopped)).toBe(false);
    }
  });

  it("stops following a job when its teams change, but not for other edits", () => {
    expect(withDraft(started, { ...draft, their_roster_id: 3 }).job).toBeNull();
    expect(withDraft(started, { ...draft, my_roster_id: 3 }).job).toBeNull();
    expect(withDraft(started, { ...draft, expand: false }).job).toBe(
      started.job,
    );
  });

  it("forgets a search that has not started when its teams change", () => {
    const starting = withSearch(EMPTY_SESSION, draft);
    const moved = withDraft(starting, { ...draft, their_roster_id: 3 });

    expect(isSearching(moved)).toBe(false);
    expect(withDraft(starting, { ...draft, expand: false })).toMatchObject({
      starting: draft,
    });
  });

  it("keeps finished results on screen after an edit", () => {
    const finished = withPoll(started, queued.id, { status: "ok", data: done });
    const edited = withDraft(finished, { ...draft, their_roster_id: 3 });

    expect(edited.job).toBe(finished.job);
    expect(edited.searched).toEqual(draft);
  });

  it("starts a new search from the first deal and every fit", () => {
    const browsing = {
      ...started,
      filter: "good",
      choice: { group: "g", key: "k" },
    } as const;

    expect(
      withStarted(withSearch(browsing, draft), { status: "ok", data: queued }),
    ).toMatchObject({
      filter: "all",
      choice: null,
    });
  });

  it("opens someone's saved search without starting one", () => {
    const opened = openedSession(done, draft);

    expect(opened).toMatchObject({ job: done, draft, searched: draft });
    expect(isSearching(opened)).toBe(false);
    expect(isSearching(openedSession(queued, draft))).toBe(true);
  });
});

describe("marks changed after a search", () => {
  const starting = withSearch(EMPTY_SESSION, draft);
  const finished = withPoll(started, queued.id, { status: "ok", data: done });

  it("take newly untouchable players out of the picks", () => {
    const picked = {
      ...EMPTY_SESSION,
      draft: { ...draft, give: ["a", "b"], get: ["x", "c"] },
    };

    expect(withMarks(picked, ["a", "c"]).draft).toMatchObject({
      give: ["b"],
      get: ["x"],
    });
  });

  it.each([
    ["starting", starting],
    ["running", started],
    ["finished", finished],
  ])("make a %s search an earlier one", (_, session) => {
    expect(session.outdated).toBe(false);
    expect(withMarks(session, ["b"])).toMatchObject({
      outdated: true,
      job: session.job,
      starting: session.starting,
    });
  });

  it("change nothing before the finder is used", () => {
    expect(withMarks(EMPTY_SESSION, ["a"])).toEqual(EMPTY_SESSION);
  });

  it("count against a search that was on its way, until the next one", () => {
    const answered = withStarted(withMarks(starting, ["b"]), {
      status: "ok",
      data: queued,
    });

    expect(answered.outdated).toBe(true);
    expect(
      withPoll(answered, queued.id, { status: "ok", data: done }).outdated,
    ).toBe(true);
    expect(withSearch(answered, draft).outdated).toBe(false);
  });

  it("still count when the search that would replace old offers fails", () => {
    const retried = withSearch(withMarks(finished, ["b"]), draft);
    const failed = { status: "error", message: "Try again." } as const;

    expect(withStarted(retried, failed).outdated).toBe(true);
    expect(withStarted(starting, failed).outdated).toBe(false);
  });
});
