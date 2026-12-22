/** Analyses that the Python Worker creates and reads, and the daily save, in the state database. */
import type { SaveStore } from "./daily-save";
import type { AnalysisStore, FailureReason } from "./run-analysis";

export class D1AnalysisStore implements AnalysisStore {
  constructor(private readonly database: D1Database) {}

  async claim(id: string, now: string): Promise<string | null> {
    const row = await this.database
      .prepare(
        `UPDATE trade_analyses SET status = 'running', started_at = ?
         WHERE analysis_id = ? AND status = 'queued' RETURNING request_json`,
      )
      .bind(now, id)
      .first<{ request_json: string }>();
    return row?.request_json ?? null;
  }

  async finish(id: string, resultJson: string, now: string): Promise<void> {
    await this.database
      .prepare(
        `UPDATE trade_analyses SET status = 'done', result_json = ?, finished_at = ?
         WHERE analysis_id = ? AND status = 'running'`,
      )
      .bind(resultJson, now, id)
      .run();
  }

  async fail(id: string, error: FailureReason, now: string): Promise<void> {
    await this.database
      .prepare(
        `UPDATE trade_analyses SET status = 'failed', error = ?, finished_at = ?
         WHERE analysis_id = ? AND status = 'running'`,
      )
      .bind(error, now, id)
      .run();
  }
}

/** The one daily save of slow data. */
export class D1SaveStore implements SaveStore {
  constructor(private readonly database: D1Database) {}

  async savedOn(): Promise<string | null> {
    return this.read("taken_on");
  }

  async latest(): Promise<string | null> {
    return this.read("document_json");
  }

  async save(
    takenOn: string,
    documentJson: string,
    now: string,
  ): Promise<void> {
    await this.database
      .prepare(
        `INSERT INTO trade_snapshots (singleton_id, taken_on, document_json, saved_at)
         VALUES (1, ?, ?, ?)
         ON CONFLICT (singleton_id) DO UPDATE SET taken_on = excluded.taken_on,
           document_json = excluded.document_json, saved_at = excluded.saved_at`,
      )
      .bind(takenOn, documentJson, now)
      .run();
  }

  private async read(
    column: "taken_on" | "document_json",
  ): Promise<string | null> {
    const row = await this.database
      .prepare(
        `SELECT ${column} AS value FROM trade_snapshots WHERE singleton_id = ?`,
      )
      .bind(1)
      .first<{ value: string }>();
    return row?.value ?? null;
  }
}
