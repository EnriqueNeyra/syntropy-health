-- Computers and browsers paired with this server, to reach it through its network door (app.store.screens). Being paired
-- only lets them through the door: whoever uses one still signs in with their own password. Only token hashes are kept.
CREATE TABLE IF NOT EXISTS screens (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    kind          TEXT NOT NULL,          -- 'app': the Mac or Windows app; 'browser'
    token_hash    TEXT NOT NULL UNIQUE,
    account_id    TEXT,                   -- who made the code it was paired with
    created_at    REAL NOT NULL,
    last_seen_at  REAL
);

CREATE TABLE IF NOT EXISTS screen_codes (
    code_hash     TEXT PRIMARY KEY,
    account_id    TEXT,
    created_at    REAL NOT NULL,
    expires_at    REAL NOT NULL
);

-- A desktop app's window gets a cookie of its own each time it enters (GET /api/screens/enter): the token the app paired
-- with stays with the app. Removed with their screen.
CREATE TABLE IF NOT EXISTS screen_cookies (
    token_hash    TEXT PRIMARY KEY,
    screen_id     TEXT NOT NULL REFERENCES screens(id) ON DELETE CASCADE,
    created_at    REAL NOT NULL
);
