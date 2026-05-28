"""
Database initialization and seed data for the Chore Calendar app.
Uses SQLite via the standard sqlite3 module.
"""
import sqlite3
import os
from datetime import datetime, timedelta

DB_PATH = os.environ.get(
    'CHORE_DB_PATH',
    os.path.join(os.path.dirname(os.path.abspath(__file__)), 'chores.db'),
)
SCHEMA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'schema.sql')


def get_db_connection():
    """Get a SQLite connection with row factory for dict-like access."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def migrate_db(conn):
    """Apply incremental schema/data migrations for existing databases."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS chore_completions (
            chore_id INTEGER NOT NULL,
            completion_date TEXT NOT NULL,
            PRIMARY KEY (chore_id, completion_date),
            FOREIGN KEY (chore_id) REFERENCES chores(id) ON DELETE CASCADE
        )
    """)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_completions_date ON chore_completions(completion_date)"
    )

    legacy = conn.execute(
        "SELECT id, start_date, end_date, recurrence, completed FROM chores WHERE completed = 1"
    ).fetchall()
    if legacy:
        for row in legacy:
            chore_id = row['id']
            if row['recurrence']:
                conn.execute(
                    "INSERT OR IGNORE INTO chore_completions (chore_id, completion_date) VALUES (?, ?)",
                    (chore_id, row['start_date']),
                )
            else:
                start = datetime.strptime(row['start_date'], '%Y-%m-%d').date()
                end = datetime.strptime(row['end_date'], '%Y-%m-%d').date()
                current = start
                while current <= end:
                    conn.execute(
                        "INSERT OR IGNORE INTO chore_completions (chore_id, completion_date) VALUES (?, ?)",
                        (chore_id, current.strftime('%Y-%m-%d')),
                    )
                    current += timedelta(days=1)
        conn.execute("UPDATE chores SET completed = 0")

    cols = {row['name'] for row in conn.execute("PRAGMA table_info(chores)").fetchall()}
    if 'created_by' not in cols:
        conn.execute("ALTER TABLE chores ADD COLUMN created_by TEXT DEFAULT NULL")
    if 'updated_at' not in cols:
        conn.execute("ALTER TABLE chores ADD COLUMN updated_at TEXT DEFAULT NULL")
    if 'updated_by' not in cols:
        conn.execute("ALTER TABLE chores ADD COLUMN updated_by TEXT DEFAULT NULL")
    if 'points' not in cols:
        conn.execute("ALTER TABLE chores ADD COLUMN points INTEGER NOT NULL DEFAULT 1")
    if 'rotation_order' not in cols:
        conn.execute("ALTER TABLE chores ADD COLUMN rotation_order TEXT DEFAULT NULL")

    conn.execute("""
        CREATE TABLE IF NOT EXISTS chore_skips (
            chore_id INTEGER NOT NULL,
            skip_date TEXT NOT NULL,
            PRIMARY KEY (chore_id, skip_date),
            FOREIGN KEY (chore_id) REFERENCES chores(id) ON DELETE CASCADE
        )
    """)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_skips_date ON chore_skips(skip_date)"
    )

    conn.execute("""
        CREATE TABLE IF NOT EXISTS accounts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL COLLATE NOCASE UNIQUE,
            password_hash TEXT NOT NULL,
            person_id INTEGER UNIQUE REFERENCES people(id) ON DELETE CASCADE,
            is_admin INTEGER NOT NULL DEFAULT 0 CHECK(is_admin IN (0, 1)),
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_accounts_person ON accounts(person_id)")

    from accounts import ensure_admin_account, migrate_person_accounts
    ensure_admin_account(conn)
    migrate_person_accounts(conn)


def init_db():
    """Initialize the database schema from schema.sql."""
    conn = get_db_connection()
    try:
        with open(SCHEMA_PATH, 'r') as f:
            schema_sql = f.read()
        conn.executescript(schema_sql)
        migrate_db(conn)
        conn.commit()
    finally:
        conn.close()


def seed_if_empty():
    """Seed default family members and login accounts if the people table is empty."""
    conn = get_db_connection()
    try:
        count = conn.execute("SELECT COUNT(*) as cnt FROM people").fetchone()['cnt']
        if count > 0:
            return

        people = [
            ('Mom', '#FF6B6B', '🧑'),
            ('Dad', '#4ECDC4', '👨'),
            ('Kid1 🧒', '#45B7D1', '🧒'),
            ('Kid2 👧', '#FFE082', '👧'),
        ]
        cur = conn.cursor()
        cur.executemany(
            "INSERT INTO people (name, color, emoji) VALUES (?, ?, ?)",
            people,
        )

        rows = conn.execute("SELECT id, name FROM people").fetchall()
        pid_map = {r['name'].split()[0]: r['id'] for r in rows}

        seed_accounts = [
            (pid_map['Mom'], 'mom'),
            (pid_map['Dad'], 'dad'),
            (pid_map['Kid1'], 'kid1'),
            (pid_map['Kid2'], 'kid2'),
        ]
        from accounts import DEFAULT_USER_PASSWORD, insert_person_account
        for person_id, username in seed_accounts:
            insert_person_account(conn, person_id, username, DEFAULT_USER_PASSWORD)

        conn.commit()
        print("✅ Seeded default family members and login accounts")
    finally:
        conn.close()
