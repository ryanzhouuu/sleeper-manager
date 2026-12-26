CREATE TABLE members (
    member_id TEXT PRIMARY KEY,
    google_sub TEXT NOT NULL UNIQUE,
    email TEXT NOT NULL,
    name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('member', 'commissioner')),
    status TEXT NOT NULL DEFAULT 'new'
        CHECK (status IN ('new', 'pending', 'approved', 'declined', 'removed')),
    sleeper_user_id TEXT,
    team_name TEXT,
    finder INTEGER NOT NULL DEFAULT 0 CHECK (finder IN (0, 1)),
    created_at TEXT NOT NULL,
    claimed_at TEXT,
    approved_at TEXT,
    last_active_at TEXT NOT NULL,
    CHECK (status NOT IN ('pending', 'approved') OR sleeper_user_id IS NOT NULL)
);
CREATE UNIQUE INDEX members_team_idx ON members (sleeper_user_id) WHERE status = 'approved';
CREATE UNIQUE INDEX members_commissioner_idx ON members (role) WHERE role = 'commissioner';

CREATE TABLE member_sessions (
    token_hash TEXT PRIMARY KEY,
    member_id TEXT NOT NULL REFERENCES members (member_id),
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE INDEX member_sessions_member_idx ON member_sessions (member_id);

CREATE TABLE trade_runs (
    member_id TEXT NOT NULL REFERENCES members (member_id),
    analysis_id TEXT NOT NULL REFERENCES trade_analyses (analysis_id),
    tool TEXT NOT NULL CHECK (tool IN ('offer', 'search')),
    roster_id INTEGER NOT NULL,
    started INTEGER NOT NULL CHECK (started IN (0, 1)),
    ran_at TEXT NOT NULL,
    PRIMARY KEY (member_id, analysis_id)
);
CREATE INDEX trade_runs_analysis_idx ON trade_runs (analysis_id);
CREATE INDEX trade_runs_recent_idx ON trade_runs (ran_at DESC);
