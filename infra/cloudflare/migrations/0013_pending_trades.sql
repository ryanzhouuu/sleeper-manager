CREATE TABLE pending_trades (
    trade_id TEXT PRIMARY KEY,
    league_id TEXT NOT NULL,
    process_week INTEGER NOT NULL,
    sides_json TEXT NOT NULL,
    entered_week INTEGER NOT NULL,
    entered_at TEXT NOT NULL
);
