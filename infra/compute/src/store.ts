/** Analysis rows in the state database that the Python Worker creates and reads. */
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
