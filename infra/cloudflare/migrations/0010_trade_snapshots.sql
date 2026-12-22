CREATE TABLE trade_snapshots (
    singleton_id INTEGER PRIMARY KEY CHECK (singleton_id = 1),
    taken_on TEXT NOT NULL,
    document_json TEXT NOT NULL,
    saved_at TEXT NOT NULL
);
