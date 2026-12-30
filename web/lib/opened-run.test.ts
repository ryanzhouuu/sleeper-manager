import { afterEach, describe, expect, it, vi } from "vitest";
import finderFixture from "@/test/fixtures/trade-finder.json";
import setupFixture from "@/test/fixtures/trade-setup.json";
import { SAVED_SWAP, SWAP } from "@/test/pending";
import { OPENED_OFFER, OPENED_SEARCH } from "@/test/runs";
import { finderForm } from "./finder-draft";
import { fetchRun, openRun, parseRun, runTitleOf } from "./opened-run";
import { parseTradeSetup } from "./trade";
import { parseFinder } from "./trade-finder";

const setup = parseTradeSetup(setupFixture);

afterEach(() => vi.unstubAllGlobals());

function search(request: object) {
  const document = structuredClone(OPENED_SEARCH);
  Object.assign(document.search.request, request);
  return openRun(parseRun(document));
}

describe("opening a saved run", () => {
  it("reads an offer with who ran it", async () => {
    const fetchMock = vi.fn<(url: string) => Promise<Response>>(async () =>
      Response.json(OPENED_OFFER),
    );
    vi.stubGlobal("fetch", fetchMock);

    const loaded = await fetchRun("done1");

    expect(fetchMock.mock.calls[0][0]).toBe("/manage/api/run?id=done1");
    expect(loaded).toMatchObject({
      status: "ok",
      data: {
        tool: "offer",
        by: OPENED_OFFER.by,
        analysis: { id: "done1", by: OPENED_OFFER.by },
      },
    });
  });

  it("turns a search into its results and the form that found them", () => {
    const run = search({});

    if (run.tool !== "search") throw new Error("Expected a search");
    expect(run.job).toEqual(parseFinder(finderFixture));
    expect(run.draft).toEqual({
      my_roster_id: 3,
      their_roster_id: null,
      start_week: 11,
      give: ["a"],
      get: [],
      expand: true,
      favor_recent: true,
      on_block_only: false,
      pending: false,
    });
  });

  it("restores whether a search used pending trades", () => {
    const run = search({ pending: [SAVED_SWAP] });

    if (run.tool !== "search") throw new Error("Expected a search");
    expect(run.draft.pending).toBe(true);
  });

  it.each([
    [["x"], true],
    [[], true],
    [null, false],
    [undefined, false],
  ])("restores whether %o limited it to the trade block", (on_block, only) => {
    const run = search({ on_block });

    if (run.tool !== "search") throw new Error("Expected a search");
    expect(run.draft.on_block_only).toBe(only);
    expect(run.draft).not.toHaveProperty("on_block");
  });

  it.each([
    [{}, true],
    [{ expand_give: false }, false],
    [{ give: ["a", "b", "c"], expand_give: false }, false],
    [{ give: ["a", "b", "c"], get: ["x"], expand_give: false }, true],
  ])("restores whether players could be added: %#", (request, expand) => {
    const run = search({ their_roster_id: 6, ...request });

    if (run.tool !== "search") throw new Error("Expected a search");
    expect(run.draft.expand).toBe(expand);
    const { expand_give, expand_get } = {
      ...OPENED_SEARCH.search.request,
      ...request,
    };
    const form = finderForm(run.draft);
    expect(form.get("expand_give")).toBe(String(expand_give));
    expect(form.get("expand_get")).toBe(String(expand_get));
  });

  it("survives being passed on by the server", () => {
    for (const document of [OPENED_OFFER, OPENED_SEARCH]) {
      const passed = JSON.parse(JSON.stringify(parseRun(document)));

      expect(parseRun(passed)).toEqual(parseRun(document));
    }
    expect(parseRun(OPENED_SEARCH)).not.toHaveProperty("search.request.mode");
  });

  it("keeps the pending trades a search used", () => {
    const document = structuredClone(OPENED_SEARCH);
    Object.assign(document.search.request, { pending: [SAVED_SWAP] });
    const parsed = parseRun(document);

    const { id, week, sides } = SWAP;
    expect(parsed).toMatchObject({
      search: { request: { pending: [{ id, week, sides }] } },
    });
    expect(parseRun(JSON.parse(JSON.stringify(parsed)))).toEqual(parsed);
    expect(parseRun(OPENED_SEARCH)).not.toHaveProperty(
      "search.request.pending",
    );
  });

  it("rejects a run without its result or request", () => {
    expect(() => parseRun({ ...OPENED_OFFER, tool: "search" })).toThrow();
    expect(() => parseRun({ ...OPENED_OFFER, by: null })).toThrow();
  });

  it("names the players, even one who has since left his roster", () => {
    const gone = structuredClone(setup);
    gone.teams.forEach((team) => (team.players = []));

    expect(runTitleOf(openRun(parseRun(OPENED_OFFER)), gone)).toBe(
      "Luka Dončić for Jaren Jackson Jr.",
    );
    expect(runTitleOf(search({}), setup)).toBe("deals sending Player a");
  });
});
