"""
Data access layer for the Chore Calendar app.
Provides CRUD operations for people and chores with SQLite.
"""
import json
from datetime import datetime

from accounts import insert_person_account
from database import get_db_connection
from recurrence import chore_applies_on_date, dates_for_chore_in_month, month_bounds


def _parse_people_json(people_json):
    """Parse GROUP_CONCAT people JSON, dropping null assignee placeholders."""
    if not people_json:
        return []
    try:
        people = json.loads(f"[{people_json}]")
        return [p for p in people if p.get('id') is not None]
    except (json.JSONDecodeError, TypeError):
        return []


def _load_skipped_dates(conn, chore_id, month_str=None):
    if month_str:
        month_start, month_end = month_bounds(month_str)
        rows = conn.execute(
            """SELECT skip_date FROM chore_skips
               WHERE chore_id = ? AND skip_date >= ? AND skip_date < ?
               ORDER BY skip_date""",
            (chore_id, month_start, month_end),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT skip_date FROM chore_skips WHERE chore_id = ? ORDER BY skip_date",
            (chore_id,),
        ).fetchall()
    return [r['skip_date'] for r in rows]


def _load_completed_dates(conn, chore_id, month_str=None):
    if month_str:
        month_start, month_end = month_bounds(month_str)
        rows = conn.execute(
            """SELECT completion_date FROM chore_completions
               WHERE chore_id = ? AND completion_date >= ? AND completion_date < ?
               ORDER BY completion_date""",
            (chore_id, month_start, month_end),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT completion_date FROM chore_completions WHERE chore_id = ? ORDER BY completion_date",
            (chore_id,),
        ).fetchall()
    return [r['completion_date'] for r in rows]


def _enrich_chore(conn, chore, month_str=None):
    """Attach people, occurrence_dates, completed_dates, and skipped_dates to a chore dict."""
    chore.pop('completed', None)
    chore.pop('people_json', None)
    chore['people'] = _parse_people_json(chore.get('_people_json'))
    chore.pop('_people_json', None)
    ro = chore.get('rotation_order')
    chore['rotation_order'] = json.loads(ro) if ro else None
    chore['skipped_dates'] = _load_skipped_dates(conn, chore['id'], month_str)
    if month_str:
        chore['occurrence_dates'] = dates_for_chore_in_month(
            chore, month_str, skip_dates=chore['skipped_dates']
        )
    chore['completed_dates'] = _load_completed_dates(conn, chore['id'], month_str)
    return chore


def validate_person_ids(person_ids):
    """Ensure at least one valid person id exists. Raises ValueError on failure."""
    if not person_ids:
        raise ValueError('At least one person must be assigned')
    conn = get_db_connection()
    try:
        placeholders = ','.join('?' * len(person_ids))
        rows = conn.execute(
            f"SELECT id FROM people WHERE id IN ({placeholders})",
            person_ids,
        ).fetchall()
        found = {r['id'] for r in rows}
        missing = set(person_ids) - found
        if missing:
            raise ValueError(f"Unknown person id(s): {', '.join(str(i) for i in sorted(missing))}")
    finally:
        conn.close()


# ---- People CRUD ----

def _person_public(row, username=None):
    person = dict(row)
    if username is not None:
        person['username'] = username
    return person


def list_people():
    """Return all people as a list of dicts (includes username when set)."""
    conn = get_db_connection()
    try:
        rows = conn.execute(
            """SELECT p.*, a.username
               FROM people p
               LEFT JOIN accounts a ON a.person_id = p.id
               ORDER BY p.id"""
        ).fetchall()
        return [_person_public(r) for r in rows]
    finally:
        conn.close()


def create_people(name, color, emoji, username, password):
    """Create a new person with a login account. Returns the created person dict."""
    conn = get_db_connection()
    try:
        with conn:
            cur = conn.execute(
                "INSERT INTO people (name, color, emoji) VALUES (?, ?, ?)",
                (name, color, emoji)
            )
            person_id = cur.lastrowid
            insert_person_account(conn, person_id, username, password)
        row = conn.execute(
            """SELECT p.*, a.username
               FROM people p
               LEFT JOIN accounts a ON a.person_id = p.id
               WHERE p.id = ?""",
            (person_id,),
        ).fetchone()
        return _person_public(row)
    finally:
        conn.close()


def update_people(person_id, name, color, emoji):
    """Update an existing person. Returns updated dict or None if not found."""
    conn = get_db_connection()
    try:
        existing = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
        if not existing:
            return None
        with conn:
            conn.execute(
                "UPDATE people SET name=?, color=?, emoji=? WHERE id=?",
                (name, color, emoji, person_id)
            )
        person = dict(conn.execute(
            """SELECT p.*, a.username
               FROM people p
               LEFT JOIN accounts a ON a.person_id = p.id
               WHERE p.id = ?""",
            (person_id,),
        ).fetchone())
        return _person_public(person)
    finally:
        conn.close()


def delete_people(person_id):
    """Delete a person by ID. Returns True if deleted, False if not found.

    Raises ValueError if the person is the sole assignee on any chore.
    """
    conn = get_db_connection()
    try:
        if not conn.execute("SELECT id FROM people WHERE id = ?", (person_id,)).fetchone():
            return False

        sole = conn.execute(
            """SELECT c.id, c.title FROM chores c
               JOIN chore_people cp ON c.id = cp.chore_id
               WHERE cp.person_id = ?
               GROUP BY c.id
               HAVING COUNT(cp.person_id) = 1""",
            (person_id,),
        ).fetchall()
        if sole:
            shown = ', '.join(r['title'] for r in sole[:3])
            extra = f' (+{len(sole) - 3} more)' if len(sole) > 3 else ''
            raise ValueError(f'Cannot delete: sole assignee on chore(s): {shown}{extra}')

        with conn:
            conn.execute("DELETE FROM people WHERE id = ?", (person_id,))
        return True
    finally:
        conn.close()


# ---- Shared chore fetch helper ----

def _fetch_chore(conn, chore_id, month_str=None):
    row = conn.execute(
        """SELECT c.*, GROUP_CONCAT(
            json_object('id', p.id, 'name', p.name, 'color', p.color, 'emoji', p.emoji)
        ) as people_json
        FROM chores c
        LEFT JOIN chore_people cp ON c.id = cp.chore_id
        LEFT JOIN people p ON cp.person_id = p.id
        WHERE c.id = ?
        GROUP BY c.id""",
        (chore_id,)
    ).fetchone()
    if row is None:
        return None
    chore = dict(row)
    chore['_people_json'] = chore.pop('people_json', None)
    return _enrich_chore(conn, chore, month_str)


# ---- Chores CRUD ----

def list_chores_for_month(month_str):
    """
    List all chores for a given month (YYYY-MM format).
    Returns chores with assignees, occurrence_dates, and completed_dates.
    """
    try:
        month_start, month_end = month_bounds(month_str)
    except (ValueError, AttributeError):
        month_str = datetime.now().strftime('%Y-%m')
        month_start, month_end = month_bounds(month_str)

    conn = get_db_connection()
    try:
        rows = conn.execute(
            """SELECT c.*, GROUP_CONCAT(
                json_object('id', p.id, 'name', p.name, 'color', p.color, 'emoji', p.emoji)
            ) as people_json
            FROM chores c
            LEFT JOIN chore_people cp ON c.id = cp.chore_id
            LEFT JOIN people p ON cp.person_id = p.id
            WHERE c.start_date < ? AND c.end_date >= ?
            GROUP BY c.id
            ORDER BY c.start_date""",
            (month_end, month_start)
        ).fetchall()

        if not rows:
            return []

        chore_ids = [r['id'] for r in rows]
        placeholders = ','.join('?' * len(chore_ids))
        completion_rows = conn.execute(
            f"""SELECT chore_id, completion_date FROM chore_completions
               WHERE chore_id IN ({placeholders})
               AND completion_date >= ? AND completion_date < ?
               ORDER BY chore_id, completion_date""",
            (*chore_ids, month_start, month_end),
        ).fetchall()

        completions_by_id: dict[int, list[str]] = {}
        for cr in completion_rows:
            completions_by_id.setdefault(cr['chore_id'], []).append(cr['completion_date'])

        skip_rows = conn.execute(
            f"""SELECT chore_id, skip_date FROM chore_skips
               WHERE chore_id IN ({placeholders})
               AND skip_date >= ? AND skip_date < ?
               ORDER BY chore_id, skip_date""",
            (*chore_ids, month_start, month_end),
        ).fetchall()
        skips_by_id: dict[int, list[str]] = {}
        for sr in skip_rows:
            skips_by_id.setdefault(sr['chore_id'], []).append(sr['skip_date'])

        result = []
        for r in rows:
            chore = dict(r)
            chore['_people_json'] = chore.pop('people_json', None)
            chore.pop('completed', None)
            chore.pop('people_json', None)
            chore['people'] = _parse_people_json(chore.pop('_people_json', None))
            ro = chore.get('rotation_order')
            chore['rotation_order'] = json.loads(ro) if ro else None
            chore['skipped_dates'] = skips_by_id.get(chore['id'], [])
            chore['occurrence_dates'] = dates_for_chore_in_month(
                chore, month_str, skip_dates=chore['skipped_dates']
            )
            chore['completed_dates'] = completions_by_id.get(chore['id'], [])
            result.append(chore)
        return result
    finally:
        conn.close()


def get_chore(chore_id, month_str=None):
    """Return a single chore with its people and completions, or None if not found."""
    conn = get_db_connection()
    try:
        return _fetch_chore(conn, chore_id, month_str)
    finally:
        conn.close()


def create_chore(title, description, start_date, end_date, recurrence, person_ids,
                 created_by=None, points=1, rotation_order=None):
    """Create a new chore with person assignments. Returns the created chore dict."""
    conn = get_db_connection()
    try:
        with conn:
            cur = conn.execute(
                """INSERT INTO chores (title, description, start_date, end_date, recurrence,
                                       created_by, points, rotation_order)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (title, description, start_date, end_date,
                 recurrence if recurrence else None, created_by,
                 points, json.dumps(rotation_order) if rotation_order else None)
            )
            chore_id = cur.lastrowid
            for pid in person_ids:
                conn.execute("INSERT INTO chore_people (chore_id, person_id) VALUES (?, ?)", (chore_id, pid))
        month_str = start_date[:7]
        return _fetch_chore(conn, chore_id, month_str)
    finally:
        conn.close()


def update_chore(chore_id, title, description, start_date, end_date, recurrence, person_ids,
                 updated_by=None, points=1, rotation_order=None):
    """Update a chore. Returns updated dict or None if not found."""
    conn = get_db_connection()
    try:
        if not conn.execute("SELECT id FROM chores WHERE id = ?", (chore_id,)).fetchone():
            return None
        with conn:
            conn.execute(
                """UPDATE chores
                   SET title=?, description=?, start_date=?, end_date=?, recurrence=?,
                       updated_at=datetime('now'), updated_by=?, points=?, rotation_order=?
                   WHERE id=?""",
                (title, description, start_date, end_date,
                 recurrence if recurrence else None, updated_by,
                 points, json.dumps(rotation_order) if rotation_order else None,
                 chore_id)
            )
            conn.execute("DELETE FROM chore_people WHERE chore_id = ?", (chore_id,))
            for pid in person_ids:
                conn.execute("INSERT INTO chore_people (chore_id, person_id) VALUES (?, ?)", (chore_id, pid))
            conn.execute(
                """DELETE FROM chore_completions
                   WHERE chore_id = ?
                   AND (completion_date < ? OR completion_date > ?)""",
                (chore_id, start_date, end_date),
            )
        month_str = start_date[:7]
        return _fetch_chore(conn, chore_id, month_str)
    finally:
        conn.close()


def delete_chore(chore_id):
    """Delete a chore by ID. Returns True if deleted."""
    conn = get_db_connection()
    try:
        if not conn.execute("SELECT id FROM chores WHERE id = ?", (chore_id,)).fetchone():
            return False
        with conn:
            conn.execute("DELETE FROM chores WHERE id = ?", (chore_id,))
        return True
    finally:
        conn.close()


def set_chore_complete(chore_id, date_str, completed=None, month_str=None):
    """Set or toggle completion for a chore on a specific date."""
    conn = get_db_connection()
    try:
        existing = conn.execute("SELECT * FROM chores WHERE id = ?", (chore_id,)).fetchone()
        if existing is None:
            return None

        chore = dict(existing)
        if not chore_applies_on_date(chore, date_str):
            raise ValueError(f'Chore does not occur on {date_str}')

        already_done = conn.execute(
            "SELECT 1 FROM chore_completions WHERE chore_id = ? AND completion_date = ?",
            (chore_id, date_str),
        ).fetchone() is not None

        if completed is None:
            new_done = not already_done
        else:
            new_done = bool(completed)

        with conn:
            if new_done:
                conn.execute(
                    "INSERT OR IGNORE INTO chore_completions (chore_id, completion_date) VALUES (?, ?)",
                    (chore_id, date_str),
                )
            else:
                conn.execute(
                    "DELETE FROM chore_completions WHERE chore_id = ? AND completion_date = ?",
                    (chore_id, date_str),
                )

        if month_str is None:
            month_str = date_str[:7]
        return _fetch_chore(conn, chore_id, month_str)
    finally:
        conn.close()


def get_stats(range_days=30):
    """Return per-person completion stats for the last range_days days."""
    from datetime import date, timedelta, datetime as _datetime

    today = date.today()
    range_start = (today - timedelta(days=range_days - 1)).strftime('%Y-%m-%d')
    range_end = today.strftime('%Y-%m-%d')

    conn = get_db_connection()
    try:
        people_rows = conn.execute("SELECT * FROM people ORDER BY id").fetchall()
        people = [dict(r) for r in people_rows]

        chore_rows = conn.execute(
            """SELECT c.*, GROUP_CONCAT(
                json_object('id', p.id, 'name', p.name, 'color', p.color, 'emoji', p.emoji)
               ) as people_json
               FROM chores c
               LEFT JOIN chore_people cp ON c.id = cp.chore_id
               LEFT JOIN people p ON cp.person_id = p.id
               WHERE c.start_date <= ? AND c.end_date >= ?
               GROUP BY c.id""",
            (range_end, range_start),
        ).fetchall()

        empty_person = lambda person: {**person, 'total_completions': 0, 'total_possible': 0,
                                        'completion_rate': 0.0, 'total_points': 0,
                                        'current_streak': 0, 'longest_streak': 0}

        if not chore_rows:
            return {'range_days': range_days, 'people': [empty_person(p) for p in people]}

        chore_ids = [r['id'] for r in chore_rows]
        placeholders = ','.join('?' * len(chore_ids))

        completion_rows = conn.execute(
            f"""SELECT chore_id, completion_date FROM chore_completions
               WHERE chore_id IN ({placeholders})
               AND completion_date >= ? AND completion_date <= ?""",
            (*chore_ids, range_start, range_end),
        ).fetchall()
        completions_set = {(r['chore_id'], r['completion_date']) for r in completion_rows}

        skip_rows = conn.execute(
            f"""SELECT chore_id, skip_date FROM chore_skips
               WHERE chore_id IN ({placeholders})
               AND skip_date >= ? AND skip_date <= ?""",
            (*chore_ids, range_start, range_end),
        ).fetchall()
        skips_by_chore: dict[int, list[str]] = {}
        for sr in skip_rows:
            skips_by_chore.setdefault(sr['chore_id'], []).append(sr['skip_date'])

        enriched_chores = []
        for r in chore_rows:
            chore = dict(r)
            chore['_people_json'] = chore.pop('people_json', None)
            chore['people'] = _parse_people_json(chore.get('_people_json'))
            chore.pop('_people_json', None)
            ro = chore.get('rotation_order')
            chore['rotation_order'] = json.loads(ro) if ro else None
            skips = skips_by_chore.get(chore['id'], [])
            occ_dates = []
            c = date.fromisoformat(max(chore['start_date'], range_start))
            e = date.fromisoformat(min(chore['end_date'], range_end))
            while c <= e:
                ds = c.strftime('%Y-%m-%d')
                if chore_applies_on_date(chore, ds, skip_dates=skips):
                    occ_dates.append(ds)
                c += timedelta(days=1)
            chore['occurrence_dates'] = occ_dates
            enriched_chores.append(chore)

        result_people = []
        for person in people:
            pid = person['id']
            person_chores = [c for c in enriched_chores
                             if any(p['id'] == pid for p in c['people'])]

            total_possible = sum(len(c['occurrence_dates']) for c in person_chores)
            total_completions = sum(
                1 for c in person_chores
                for d in c['occurrence_dates']
                if (c['id'], d) in completions_set
            )
            total_points = sum(
                c.get('points', 1)
                for c in person_chores
                for d in c['occurrence_dates']
                if (c['id'], d) in completions_set
            )
            completion_rate = (total_completions / total_possible) if total_possible else 0.0

            days_with_chores: dict[str, dict] = {}
            for c in person_chores:
                for d in c['occurrence_dates']:
                    days_with_chores.setdefault(d, {'total': 0, 'done': 0})
                    days_with_chores[d]['total'] += 1
                    if (c['id'], d) in completions_set:
                        days_with_chores[d]['done'] += 1

            all_done_days = {
                d for d, info in days_with_chores.items()
                if info['total'] > 0 and info['done'] == info['total']
            }

            current_streak = 0
            d = today
            while d.strftime('%Y-%m-%d') >= range_start:
                ds = d.strftime('%Y-%m-%d')
                if ds in days_with_chores:
                    if ds in all_done_days:
                        current_streak += 1
                    else:
                        break
                d -= timedelta(days=1)

            longest_streak = 0
            run = 0
            for ds in sorted(days_with_chores):
                if days_with_chores[ds]['total'] > 0:
                    if ds in all_done_days:
                        run += 1
                        longest_streak = max(longest_streak, run)
                    else:
                        run = 0

            result_people.append({
                **person,
                'total_completions': total_completions,
                'total_possible': total_possible,
                'completion_rate': round(completion_rate, 3),
                'total_points': total_points,
                'current_streak': current_streak,
                'longest_streak': longest_streak,
            })

        return {'range_days': range_days, 'people': result_people}
    finally:
        conn.close()


def skip_chore_date(chore_id, date_str, skipped=None, month_str=None):
    """Set or toggle the skip flag for a chore on a specific date.

    Returns updated chore dict or None if chore not found.
    Raises ValueError if date is outside the chore's range.
    """
    conn = get_db_connection()
    try:
        existing = conn.execute("SELECT * FROM chores WHERE id = ?", (chore_id,)).fetchone()
        if existing is None:
            return None

        chore = dict(existing)
        if date_str < chore['start_date'] or date_str > chore['end_date']:
            raise ValueError(f'Date {date_str} is outside chore range')

        already_skipped = conn.execute(
            "SELECT 1 FROM chore_skips WHERE chore_id = ? AND skip_date = ?",
            (chore_id, date_str),
        ).fetchone() is not None

        new_skipped = (not already_skipped) if skipped is None else bool(skipped)

        with conn:
            if new_skipped:
                conn.execute(
                    "INSERT OR IGNORE INTO chore_skips (chore_id, skip_date) VALUES (?, ?)",
                    (chore_id, date_str),
                )
            else:
                conn.execute(
                    "DELETE FROM chore_skips WHERE chore_id = ? AND skip_date = ?",
                    (chore_id, date_str),
                )

        if month_str is None:
            month_str = date_str[:7]
        return _fetch_chore(conn, chore_id, month_str)
    finally:
        conn.close()
