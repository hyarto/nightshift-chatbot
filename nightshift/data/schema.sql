-- SQLite schema (loaded by nightshift.storage.Storage). Edit here, not in Python.
CREATE TABLE IF NOT EXISTS sessions (
    id       TEXT PRIMARY KEY,
    state    TEXT NOT NULL,          -- JSON: blackboard snapshot, grammar history, flags
    created  REAL NOT NULL,
    updated  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS turns (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    turn       INTEGER NOT NULL,
    role       TEXT NOT NULL,        -- user | bot
    text       TEXT NOT NULL,
    rule_id    TEXT,
    meta       TEXT,                 -- JSON
    ts         REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_turns_session ON turns(session_id, turn);

-- Episodic cache for delayed callbacks (idea #3)
CREATE TABLE IF NOT EXISTS episodes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  TEXT NOT NULL,
    entity      TEXT NOT NULL,
    cat         TEXT NOT NULL,
    sentiment   TEXT NOT NULL,
    weight      REAL NOT NULL,
    first_turn  INTEGER NOT NULL,
    last_turn   INTEGER NOT NULL,    -- last time the *user* mentioned it
    mentions    INTEGER NOT NULL DEFAULT 1,
    called_back INTEGER NOT NULL DEFAULT 0,
    snippet     TEXT,
    ts          REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_episodes_session ON episodes(session_id, called_back);

-- Cooldown bookkeeping for rules and rule groups
CREATE TABLE IF NOT EXISTS rule_usage (
    session_id TEXT NOT NULL,
    rule_id    TEXT NOT NULL,        -- rule id or "g:<group>"
    last_turn  INTEGER NOT NULL,
    uses       INTEGER NOT NULL,
    PRIMARY KEY (session_id, rule_id)
);
