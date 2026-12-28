CREATE TABLE untouchables (
    member_id TEXT NOT NULL REFERENCES members (member_id),
    player_id TEXT NOT NULL,
    marked_at TEXT NOT NULL,
    PRIMARY KEY (member_id, player_id)
);
