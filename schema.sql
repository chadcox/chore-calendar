-- Household Chore Calendar Schema
-- SQLite schema for people, chores, chore_people, and per-date completions

CREATE TABLE IF NOT EXISTS people (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    color TEXT NOT NULL DEFAULT '#FF6B6B',
    emoji TEXT NOT NULL DEFAULT '🧑'
);

CREATE TABLE IF NOT EXISTS chores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT DEFAULT '',
    start_date TEXT NOT NULL,  -- YYYY-MM-DD
    end_date TEXT NOT NULL,    -- YYYY-MM-DD
    completed INTEGER NOT NULL DEFAULT 0 CHECK(completed IN (0,1)),
    recurrence TEXT DEFAULT NULL CHECK(recurrence IS NULL OR recurrence IN ('daily', 'weekly', 'monthly')),
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    created_by TEXT DEFAULT NULL,
    updated_at TEXT DEFAULT NULL,
    updated_by TEXT DEFAULT NULL,
    points INTEGER NOT NULL DEFAULT 1,
    rotation_order TEXT DEFAULT NULL  -- JSON array of person_ids, e.g. '[1,2,3]'
);

CREATE TABLE IF NOT EXISTS chore_people (
    chore_id INTEGER NOT NULL,
    person_id INTEGER NOT NULL,
    PRIMARY KEY (chore_id, person_id),
    FOREIGN KEY (chore_id) REFERENCES chores(id) ON DELETE CASCADE,
    FOREIGN KEY (person_id) REFERENCES people(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS chore_completions (
    chore_id INTEGER NOT NULL,
    completion_date TEXT NOT NULL,  -- YYYY-MM-DD
    PRIMARY KEY (chore_id, completion_date),
    FOREIGN KEY (chore_id) REFERENCES chores(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS chore_skips (
    chore_id INTEGER NOT NULL,
    skip_date TEXT NOT NULL,  -- YYYY-MM-DD
    PRIMARY KEY (chore_id, skip_date),
    FOREIGN KEY (chore_id) REFERENCES chores(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_chores_dates ON chores(start_date, end_date);
CREATE INDEX IF NOT EXISTS idx_chore_people_person ON chore_people(person_id);
CREATE INDEX IF NOT EXISTS idx_completions_date ON chore_completions(completion_date);
CREATE INDEX IF NOT EXISTS idx_skips_date ON chore_skips(skip_date);

CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL COLLATE NOCASE UNIQUE,
    password_hash TEXT NOT NULL,
    person_id INTEGER UNIQUE REFERENCES people(id) ON DELETE CASCADE,
    is_admin INTEGER NOT NULL DEFAULT 0 CHECK(is_admin IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_accounts_person ON accounts(person_id);
