"""Account storage and authentication for people and the family admin."""
import os
import re
import sqlite3

from database import get_db_connection
from passwords import hash_password, verify_password


DEFAULT_USER_PASSWORD = os.environ.get('CHORE_DEFAULT_USER_PASSWORD', 'changeme')


def admin_username() -> str:
    return os.environ.get('CHORE_AUTH_USER', 'family')


def admin_password() -> str:
    return os.environ.get('CHORE_AUTH_PASSWORD', 'changeme')


def _slug_username(name: str) -> str:
    slug = re.sub(r'[^a-zA-Z0-9]+', '', name.lower())
    return slug or 'user'


def _public_account(row) -> dict:
    data = dict(row)
    data.pop('password_hash', None)
    data['is_admin'] = bool(data.get('is_admin'))
    return data


def ensure_admin_account(conn=None) -> None:
    """Create or refresh the family admin account from environment variables."""
    own_conn = conn is None
    if own_conn:
        conn = get_db_connection()
    try:
        existing = conn.execute(
            "SELECT id, password_hash FROM accounts WHERE username = ? COLLATE NOCASE",
            (admin_username(),),
        ).fetchone()
        if existing:
            if not verify_password(admin_password(), existing['password_hash']):
                conn.execute(
                    "UPDATE accounts SET password_hash = ?, is_admin = 1 WHERE id = ?",
                    (hash_password(admin_password()), existing['id']),
                )
            else:
                conn.execute(
                    "UPDATE accounts SET is_admin = 1 WHERE id = ?",
                    (existing['id'],),
                )
        else:
            conn.execute(
                """INSERT INTO accounts (username, password_hash, person_id, is_admin)
                   VALUES (?, ?, NULL, 1)""",
                (admin_username(), hash_password(admin_password())),
            )
        if own_conn:
            conn.commit()
    finally:
        if own_conn:
            conn.close()


def migrate_person_accounts(conn) -> None:
    """Backfill login accounts for people that do not have one yet."""
    rows = conn.execute(
        """SELECT p.id, p.name FROM people p
           LEFT JOIN accounts a ON a.person_id = p.id
           WHERE a.id IS NULL"""
    ).fetchall()
    for row in rows:
        base = _slug_username(row['name'])
        username = base
        suffix = 1
        while conn.execute(
            "SELECT 1 FROM accounts WHERE username = ? COLLATE NOCASE",
            (username,),
        ).fetchone():
            username = f'{base}{suffix}'
            suffix += 1
        conn.execute(
            """INSERT INTO accounts (username, password_hash, person_id, is_admin)
               VALUES (?, ?, ?, 0)""",
            (username, hash_password(DEFAULT_USER_PASSWORD), row['id']),
        )


def _account_from_row(row) -> dict:
    display_name = row['person_name'] if row['person_id'] else 'Family Admin'
    return {
        'id': row['id'],
        'username': row['username'],
        'person_id': row['person_id'],
        'is_admin': bool(row['is_admin']),
        'display_name': display_name,
    }


def lookup_account(*, account_id: int | None = None, username: str | None = None) -> dict | None:
    if account_id is None and not username:
        return None
    conn = get_db_connection()
    try:
        if account_id is not None:
            row = conn.execute(
                """SELECT a.*, p.name AS person_name
                   FROM accounts a
                   LEFT JOIN people p ON p.id = a.person_id
                   WHERE a.id = ?""",
                (account_id,),
            ).fetchone()
        else:
            row = conn.execute(
                """SELECT a.*, p.name AS person_name
                   FROM accounts a
                   LEFT JOIN people p ON p.id = a.person_id
                   WHERE a.username = ? COLLATE NOCASE""",
                (username.strip(),),
            ).fetchone()
        return _account_from_row(row) if row else None
    finally:
        conn.close()


def authenticate(username: str, password: str) -> dict | None:
    conn = get_db_connection()
    try:
        row = conn.execute(
            """SELECT a.*, p.name AS person_name
               FROM accounts a
               LEFT JOIN people p ON p.id = a.person_id
               WHERE a.username = ? COLLATE NOCASE""",
            (username.strip(),),
        ).fetchone()
        if row is None or not verify_password(password, row['password_hash']):
            return None
        return _account_from_row(row)
    finally:
        conn.close()


def insert_person_account(conn, person_id: int, username: str, password: str) -> None:
    """Insert a person login using an existing connection (caller manages commit)."""
    conn.execute(
        """INSERT INTO accounts (username, password_hash, person_id, is_admin)
           VALUES (?, ?, ?, 0)""",
        (username.strip(), hash_password(password), person_id),
    )


def create_person_account(person_id: int, username: str, password: str) -> dict:
    conn = get_db_connection()
    try:
        with conn:
            insert_person_account(conn, person_id, username, password)
            account_id = conn.execute(
                "SELECT id FROM accounts WHERE person_id = ?",
                (person_id,),
            ).fetchone()['id']
        row = conn.execute(
            """SELECT a.*, p.name AS person_name
               FROM accounts a
               LEFT JOIN people p ON p.id = a.person_id
               WHERE a.id = ?""",
            (account_id,),
        ).fetchone()
        return _public_account(row)
    finally:
        conn.close()


def reset_account_password(person_id: int, password: str) -> bool:
    conn = get_db_connection()
    try:
        row = conn.execute(
            "SELECT id FROM accounts WHERE person_id = ?",
            (person_id,),
        ).fetchone()
        if row is None:
            return False
        with conn:
            conn.execute(
                "UPDATE accounts SET password_hash = ? WHERE person_id = ?",
                (hash_password(password), person_id),
            )
        return True
    finally:
        conn.close()


def delete_account_for_person(person_id: int) -> None:
    conn = get_db_connection()
    try:
        with conn:
            conn.execute("DELETE FROM accounts WHERE person_id = ?", (person_id,))
    finally:
        conn.close()


def get_account_username_for_person(person_id: int) -> str | None:
    conn = get_db_connection()
    try:
        row = conn.execute(
            "SELECT username FROM accounts WHERE person_id = ?",
            (person_id,),
        ).fetchone()
        return row['username'] if row else None
    finally:
        conn.close()
