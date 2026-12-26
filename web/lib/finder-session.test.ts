import { describe, expect, it } from "vitest";
import finderFixture from "@/test/fixtures/trade-finder.json";
import setupFixture from "@/test/fixtures/trade-setup.json";
import { emptyFinder } from "./finder-draft";
import {
  EMPTY_SESSION,
  isSearching,
  withDraft,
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

  it("asks for the owner key without losing the search or earlier results", () => {
    const finished = withPoll(started, queued.id, { status: "ok", data: done });
    const other = { ...draft, favor_recent: true };
    const locked = withStarted(withSearch(finished, other), {
      status: "locked",
      rejected: true,
    });

    expect(locked).toMatchObject({
      starting: null,
      draft: other,
      searched: draft,
      locked: { rejected: true },
    });
    expect(locked.job).toBe(finished.job);
    expect(withSearch(locked, other).locked).toBeNull();
    expect(withDraft(locked, draft).locked).toBeNull();
    expect(
      withPoll(started, queued.id, { status: "locked", rejected: false }),
    ).toMatchObject({ draft, job: null, locked: { rejected: false } });
  });

  it("stops following a job when its teams change, but not for other edits", () => {
    expect(withDraft(started, { ...draft, their_roster_id: 3 }).job).toBeNull();
    expect(withDraft(started, { ...draft, my_roster_id: 3 }).job).toBeNull();
    expect(withDraft(started, { ...draft, protected: ["b"] }).job).toBe(
      started.job,
    );
  });

  it("forgets a search that has not started when its teams change", () => {
    const starting = withSearch(EMPTY_SESSION, draft);
    const moved = withDraft(starting, { ...draft, their_roster_id: 3 });

    expect(isSearching(moved)).toBe(false);
    expect(withDraft(starting, { ...draft, protected: ["b"] })).toMatchObject({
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
});
