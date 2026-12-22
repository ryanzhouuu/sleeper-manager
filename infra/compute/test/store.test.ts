import { readFileSync } from "node:fs";
import { join } from "node:path";
import { DatabaseSync } from "node:sqlite";
import { beforeEach, expect, test } from "vitest";
import { D1AnalysisStore } from "../src/store";

const MIGRATION = join(
  import.meta.dirname,
  "../../cloudflare/migrations/0009_trade_analyses.sql",
);
const NOW = "2026-12-22T18:00:00.000Z";
let database: DatabaseSync;
let store: D1AnalysisStore;

/** The real migration behind the two D1 calls the store makes. */
function asD1(sqlite: DatabaseSync): D1Database {
  return {
    prepare: (query: string) => ({
      bind: (...values: string[]) => ({
        first: async () => sqlite.prepare(query).get(...values) ?? null,
        run: async () => sqlite.prepare(query).run(...values),
      }),
    }),
  } as unknown as D1Database;
}

function row() {
  return database.prepare("SELECT * FROM trade_analyses").get();
}

beforeEach(() => {
  database = new DatabaseSync(":memory:");
  database.exec(readFileSync(MIGRATION, "utf8"));
  database.exec(
    `INSERT INTO trade_analyses
     (analysis_id, league_id, request_hash, request_json, status, created_at)
     VALUES ('one', 'L', 'hash', '{"schema": 1}', 'queued', '${NOW}')`,
  );
  store = new D1AnalysisStore(asD1(database));
});

test("only the first claim gets the request", async () => {
  expect(await store.claim("one", NOW)).toBe('{"schema": 1}');
  expect(await store.claim("one", NOW)).toBeNull();
  expect(await store.claim("missing", NOW)).toBeNull();
  expect(row()).toMatchObject({ status: "running", started_at: NOW });
});

test("finishing saves the document", async () => {
  await store.claim("one", NOW);
  await store.finish("one", '{"schema": 1}', NOW);

  expect(row()).toMatchObject({
    status: "done",
    result_json: '{"schema": 1}',
    error: null,
    finished_at: NOW,
  });
});

test("a late failure does not replace a finished result", async () => {
  await store.claim("one", NOW);
  await store.finish("one", "{}", NOW);
  await store.fail("one", "crashed", NOW);

  expect(row()).toMatchObject({ status: "done", error: null });
});

test("failing records the reason", async () => {
  await store.claim("one", NOW);
  await store.fail("one", "crashed", NOW);

  expect(row()).toMatchObject({ status: "failed", error: "crashed" });
});
