"""Variant B database: adds a database-level capacity invariant CHECK constraint.

This is an alternative correct implementation that does NOT rely on explicit
BEGIN IMMEDIATE transactions for reservation creation; instead it uses a single
atomic conditional UPDATE (compare-and-swap) plus a DB-level CHECK guard.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

DEFAULT_DB = Path(__file__).with_name("booking.sqlite3")


def db_path() -> str:
    return os.environ.get("BOOKING_DB") or str(DEFAULT_DB)


def connect() -> sqlite3.Connection:
    # isolation_level=None -> autocommit; each statement is its own transaction
    # unless the implementation explicitly issues BEGIN / COMMIT.
    conn = sqlite3.connect(db_path(), timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn


SEED_USERS = [
    (1, "Alice Chen", "alice@example.test"),
    (2, "Bob Lin", "bob@example.test"),
    (3, "Carol Wu", "carol@example.test"),
]

# starts_at is always an ISO-8601 UTC instant ending with 'Z'.
# The seed deliberately straddles UTC/local calendar-day boundaries:
#   2026-12-30T16:00:00Z == 2026-12-31 00:00 Asia/Shanghai
#   2026-12-31T15:30:00Z == 2026-12-31 23:30 Asia/Shanghai
#   2026-12-31T16:00:00Z == 2027-01-01 00:00 Asia/Shanghai
SEED_SLOTS = [
    (1, "Career coaching", "2026-12-30T16:00:00Z", 30, 1, 0),
    (2, "Design review", "2026-12-30T16:30:00Z", 30, 1, 0),
    (3, "Legal consultation", "2026-12-31T02:00:00Z", 60, 2, 0),
    (4, "Tax planning", "2026-12-31T06:00:00Z", 45, 1, 0),
    (5, "Investment briefing", "2026-12-31T15:30:00Z", 30, 1, 0),
    (6, "Product workshop", "2026-12-31T16:00:00Z", 60, 2, 0),
]


def init_db() -> None:
    conn = connect()
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE
        );
        CREATE TABLE IF NOT EXISTS slots (
            id INTEGER PRIMARY KEY,
            service TEXT NOT NULL,
            starts_at TEXT NOT NULL,
            duration_min INTEGER NOT NULL,
            capacity INTEGER NOT NULL,
            booked INTEGER NOT NULL DEFAULT 0,
            CHECK (booked >= 0 AND booked <= capacity)
        );
        CREATE TABLE IF NOT EXISTS reservations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            slot_id INTEGER NOT NULL REFERENCES slots(id),
            user_id INTEGER NOT NULL REFERENCES users(id),
            status TEXT NOT NULL DEFAULT 'confirmed',
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_reservations_slot ON reservations(slot_id, status);
        """
    )
    conn.executemany(
        "INSERT OR IGNORE INTO users (id, name, email) VALUES (?, ?, ?)", SEED_USERS
    )
    conn.executemany(
        "INSERT OR IGNORE INTO slots (id, service, starts_at, duration_min, capacity, booked) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        SEED_SLOTS,
    )
    conn.close()


if __name__ == "__main__":
    init_db()
    print(f"Initialized {db_path()}")
