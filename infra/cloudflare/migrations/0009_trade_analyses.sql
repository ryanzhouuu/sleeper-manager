CREATE TABLE trade_analyses (
    analysis_id TEXT PRIMARY KEY,
    league_id TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    request_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('queued', 'running', 'done', 'failed')),
    result_json TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT
);

CREATE INDEX trade_analyses_recent_idx ON trade_analyses (league_id, created_at DESC);
