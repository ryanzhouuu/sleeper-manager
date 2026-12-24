import { readFileSync } from "node:fs";
import { join } from "node:path";
import { DatabaseSync } from "node:sqlite";
import { beforeEach, expect, test } from "vitest";
import { D1AnalysisStore, D1PricingStore, D1SaveStore } from "../src/store";

const MIGRATIONS = ["0009_trade_analyses.sql", "0010_trade_snapshots.sql"].map(
  (name) => join(import.meta.dirname, "../../cloudflare/migrations", name),
);
const NOW = "2026-12-22T18:00:00.000Z";
let database: DatabaseSync;
let store: D1AnalysisStore;

/** The real migration behind the two D1 calls the store makes. */
function asD1(sqlite: DatabaseSync): D1Database {
  return {
    prepare: (query: string) => ({
      bind: (...values: (string | number)[]) => ({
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
  for (const path of MIGRATIONS) database.exec(readFileSync(path, "utf8"));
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

test("a new save replaces the last one", async () => {
  const saves = new D1SaveStore(asD1(database));
  expect(await saves.savedOn()).toBeNull();
  expect(await saves.latest()).toBeNull();

  await saves.save("2026-12-22", '{"format": 1}', NOW);
  await saves.save("2026-12-23", '{"format": 1, "season": 2026}', NOW);

  expect(await saves.savedOn()).toBe("2026-12-23");
  expect(await saves.latest()).toBe('{"format": 1, "season": 2026}');
});

const SAVED = "2026-12-23T10:01:00.000Z";
const TRY = "2026-12-23T10:02:00.000Z";
const PRICING = '{"mode": "league_values", "league_id": "L"}';

function addPricing(
  id: string,
  status: string,
  createdAt: string,
  result: string | null = null,
) {
  database
    .prepare(
      `INSERT INTO trade_analyses
       (analysis_id, league_id, request_hash, request_json, status, result_json, created_at)
       VALUES (?, 'L', 'prices', ?, ?, ?, ?)`,
    )
    .run(id, PRICING, status, result, createdAt);
}

test("a new save repeats the newest pricing request once", async () => {
  const pricing = new D1PricingStore(asD1(database));
  await new D1SaveStore(asD1(database)).save("2026-12-23", "{}", SAVED);
  addPricing("old", "done", "2026-12-23T04:00:00.123456+00:00", "{}");

  expect(await pricing.queueUnlessPriced("daily", TRY)).toBe(true);
  expect(await store.claim("daily", TRY)).toBe(PRICING);
  await store.finish("daily", '{"schema": 1}', TRY);

  expect(await pricing.queueUnlessPriced("again", TRY)).toBe(false);
});

test.each([
  ["failed", null],
  ["done", '{"schema": 1, "error": {"code": "source_unavailable"}}'],
])("the second try repeats a %s pricing", async (status, result) => {
  await new D1SaveStore(asD1(database)).save("2026-12-23", "{}", SAVED);
  addPricing("first", status, TRY, result);

  expect(
    await new D1PricingStore(asD1(database)).queueUnlessPriced("second", TRY),
  ).toBe(true);
});

test("offers alone give nothing to price", async () => {
  await new D1SaveStore(asD1(database)).save("2026-12-23", "{}", SAVED);

  expect(
    await new D1PricingStore(asD1(database)).queueUnlessPriced("daily", TRY),
  ).toBe(false);
});
