"""SQLite: путешествия, расходы, активный кошелёк."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def connect(db_path: str) -> sqlite3.Connection:
    p = Path(db_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(p, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS trips (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            from_country TEXT NOT NULL,
            to_country TEXT NOT NULL,
            from_currency TEXT NOT NULL,
            to_currency TEXT NOT NULL,
            from_per_to REAL NOT NULL,
            initial_from REAL NOT NULL,
            initial_to REAL NOT NULL,
            rate_override REAL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            trip_id INTEGER NOT NULL,
            amount_to REAL NOT NULL,
            amount_from REAL NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (trip_id) REFERENCES trips(id)
        );
        CREATE TABLE IF NOT EXISTS user_prefs (
            user_id INTEGER PRIMARY KEY,
            active_trip_id INTEGER
        );
        """
    )
    conn.commit()


def _ts() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def create_trip(
    conn: sqlite3.Connection,
    user_id: int,
    *,
    title: str,
    from_country: str,
    to_country: str,
    from_currency: str,
    to_currency: str,
    from_per_to: float,
    initial_from: float,
    initial_to: float,
) -> int:
    cur = conn.execute(
        """
        INSERT INTO trips (
            user_id, title, from_country, to_country, from_currency, to_currency,
            from_per_to, initial_from, initial_to, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            title,
            from_country,
            to_country,
            from_currency,
            to_currency,
            from_per_to,
            initial_from,
            initial_to,
            _ts(),
        ),
    )
    trip_id = int(cur.lastrowid)
    set_active_trip(conn, user_id, trip_id)
    conn.commit()
    return trip_id


def list_trips(conn: sqlite3.Connection, user_id: int) -> list[sqlite3.Row]:
    cur = conn.execute(
        "SELECT * FROM trips WHERE user_id = ? ORDER BY id DESC",
        (user_id,),
    )
    return list(cur.fetchall())


def get_trip(conn: sqlite3.Connection, trip_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM trips WHERE id = ?", (trip_id,)).fetchone()


def set_active_trip(conn: sqlite3.Connection, user_id: int, trip_id: int) -> None:
    conn.execute(
        """
        INSERT INTO user_prefs (user_id, active_trip_id) VALUES (?, ?)
        ON CONFLICT(user_id) DO UPDATE SET active_trip_id = excluded.active_trip_id
        """,
        (user_id, trip_id),
    )
    conn.commit()


def get_active_trip(conn: sqlite3.Connection, user_id: int) -> sqlite3.Row | None:
    row = conn.execute(
        "SELECT active_trip_id FROM user_prefs WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    if not row or row["active_trip_id"] is None:
        trips = list_trips(conn, user_id)
        return trips[0] if trips else None
    return get_trip(conn, int(row["active_trip_id"]))


def effective_from_per_to(trip: sqlite3.Row) -> float:
    if trip["rate_override"] is not None:
        return float(trip["rate_override"])
    return float(trip["from_per_to"])


def spent_to(conn: sqlite3.Connection, trip_id: int) -> float:
    row = conn.execute(
        "SELECT COALESCE(SUM(amount_to), 0) AS s FROM expenses WHERE trip_id = ?",
        (trip_id,),
    ).fetchone()
    return float(row["s"])


def add_expense(conn: sqlite3.Connection, trip: sqlite3.Row, amount_to: float) -> int:
    if amount_to <= 0:
        raise ValueError("Сумма должна быть больше нуля")
    rate = effective_from_per_to(trip)
    amount_from = amount_to * rate
    cur = conn.execute(
        """
        INSERT INTO expenses (trip_id, amount_to, amount_from, created_at)
        VALUES (?, ?, ?, ?)
        """,
        (int(trip["id"]), amount_to, amount_from, _ts()),
    )
    conn.commit()
    return int(cur.lastrowid)


def list_expenses(conn: sqlite3.Connection, trip_id: int) -> list[sqlite3.Row]:
    cur = conn.execute(
        "SELECT * FROM expenses WHERE trip_id = ? ORDER BY id ASC",
        (trip_id,),
    )
    return list(cur.fetchall())


def set_rate(conn: sqlite3.Connection, trip_id: int, from_per_to: float) -> None:
    if from_per_to <= 0:
        raise ValueError("Курс должен быть положительным")
    conn.execute("UPDATE trips SET rate_override = ? WHERE id = ?", (from_per_to, trip_id))
    conn.commit()


def clear_rate_override(conn: sqlite3.Connection, trip_id: int) -> None:
    conn.execute("UPDATE trips SET rate_override = NULL WHERE id = ?", (trip_id,))
    conn.commit()