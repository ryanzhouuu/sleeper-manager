/** One saved offer or search, opened from analytics without running it again. */
import { runTitle } from "./analytics";
import type { FinderDraft } from "./finder-draft";
import type { RanBy } from "./format";
import { boolean, list, nullable, number, row, text } from "./grade-reader";
import { read, type Loaded } from "./loaded";
import { pendingField } from "./pending";
import {
  parseAnalysis,
  ranByList,
  type Analysis,
  type NamedPlayer,
  type TradeSetup,
} from "./trade";
import { parseFinder, type FinderJob } from "./trade-finder";

export type OpenedRun = { by: RanBy[] } & (
  | { tool: "offer"; analysis: Analysis }
  | { tool: "search"; job: FinderJob; draft: FinderDraft }
);

type RunDocument = { status: "run"; by: RanBy[] } & (
  | { tool: "offer"; analysis: Analysis }
  | {
      tool: "search";
      search: FinderJob & { request: ReturnType<typeof searchRequest> };
    }
);

/** Checked in the Worker's own shape, since the server passes it on to be read again. */
export function parseRun(value: unknown): RunDocument {
  const found = row(value);
  const by = ranByList(found.by);
  if (found.tool === "offer")
    return {
      status: "run",
      tool: "offer",
      by,
      analysis: parseAnalysis({ ...row(found.analysis), by }),
    };
  if (found.tool !== "search") throw new Error("Unknown tool");
  const search = row(found.search);
  return {
    status: "run",
    tool: "search",
    by,
    search: {
      ...parseFinder({ ...search, status: "trade_finder" }),
      request: searchRequest(search.request),
    },
  };
}

function searchRequest(value: unknown) {
  const request = row(value);
  return {
    my_roster_id: nullable(request.my_roster_id, number),
    their_roster_id: nullable(request.their_roster_id, number),
    start_week: number(request.start_week),
    give: list(request.give, text),
    get: list(request.get, text),
    expand_give: boolean(request.expand_give),
    expand_get: boolean(request.expand_get),
    favor_recent: boolean(request.favor_recent),
    on_block: nullable(request.on_block ?? null, (ids) => list(ids, text)),
    ...pendingField(request.pending),
  };
}

export function openRun(document: RunDocument): OpenedRun {
  if (document.tool === "offer")
    return {
      tool: "offer",
      by: document.by,
      analysis: document.analysis,
    };
  const { request, ...job } = document.search;
  const {
    my_roster_id,
    expand_give,
    expand_get,
    on_block,
    pending = [],
    ...shared
  } = request;
  return {
    tool: "search",
    by: document.by,
    job,
    draft: {
      ...shared,
      ...(my_roster_id === null ? {} : { my_roster_id }),
      /** An empty side is always open, so only a picked one shows the setting. */
      expand:
        (request.give.length > 0 && expand_give) ||
        (request.get.length > 0 && expand_get),
      on_block_only: on_block !== null,
      pending: pending.length > 0,
    },
  };
}

export function fetchRun(id: string): Promise<Loaded<OpenedRun>> {
  const query = new URLSearchParams({ id });
  return read(`/manage/api/run?${query}`, "run", (value) =>
    openRun(parseRun(value)),
  );
}

export function runTitleOf(run: OpenedRun, setup: TradeSetup): string {
  const players = (saved: NamedPlayer[], ids: string[]) => {
    const name = playerNames(setup, saved);
    return ids.map((id) => ({ id, name: name(id) }));
  };
  if (run.tool === "search") {
    const { result } = run.job;
    const saved =
      result && "offers" in result
        ? result.offers.flatMap(({ grades: [mine] }) => [
            ...mine.give,
            ...mine.get,
          ])
        : [];
    return runTitle({
      tool: "search",
      teams: 2,
      give: players(saved, run.draft.give),
      get: players(saved, run.draft.get),
    });
  }
  const { request } = run.analysis;
  if ("sides" in request)
    return runTitle({
      tool: "offer",
      teams: request.sides.length,
      give: [],
      get: [],
    });
  const saved = savedPlayers(run.analysis);
  return runTitle({
    tool: "offer",
    teams: 2,
    give: players(saved, request.give),
    get: players(saved, request.get),
  });
}

/** Everyone a finished result names. */
export function savedPlayers({ result }: Analysis): NamedPlayer[] {
  if (result === null || "error" in result) return [];
  return "grades" in result
    ? result.grades.flatMap(({ give }) => give)
    : [...result.give, ...result.get];
}

/** A finished result keeps its own names, since traded players may have moved since. */
export function playerNames(
  setup: TradeSetup,
  saved: NamedPlayer[],
): (id: string) => string {
  const known = new Map(
    [...setup.teams.flatMap((team) => team.players), ...saved].map(
      ({ id, name }) => [id, name],
    ),
  );
  return (id) => known.get(id) ?? `player ${id}`;
}
