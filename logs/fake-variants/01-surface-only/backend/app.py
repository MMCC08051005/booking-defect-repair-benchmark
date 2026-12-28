"""Booking service — INITIAL (BUGGY) WORKSPACE.

This file is the starting point of the defect-repair task. It boots cleanly and
passes basic smoke checks, but contains three real cross-cutting defects:
  BUG-1  Concurrent reservation oversell (check-then-act without atomic guard)
  BUG-2  UTC / local calendar-day offset ignored when listing slots by date+tz
  BUG-3  Cancellation not atomic (duplicate cancel double-decrements capacity)

The fourth defect (BUG-4) lives in frontend/src/App.tsx: optimistic UI update
is not rolled back when the API rejects the request.

Public API contract (all black-box):
  GET  /api/health
  GET  /api/users
  GET  /api/slots?date=YYYY-MM-DD&tz=<IANA>
  GET  /api/slots/{slot_id}
  GET  /api/reservations?user_id=&slot_id=
  GET  /api/search?q=
  POST /api/reservations                 {"slot_id","user_id","note"}
  POST /api/reservations/{res_id}/cancel
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel

from db import connect, init_db

init_db()

app = FastAPI(title="Booking Service (initial buggy workspace)", version="1.0.0")


class ReservationIn(BaseModel):
    slot_id: int
    user_id: int
    note: str = ""


def _serialize_slot(row, tz: str) -> dict:
    # BUG-2: slice the UTC ISO string directly instead of converting to `tz`.
    # The `tz` parameter is accepted for API compatibility but ignored.
    utc_dt = datetime.fromisoformat(row["starts_at"].replace("Z", "+00:00")).astimezone(
        timezone.utc
    )
    return {
        "id": row["id"],
        "service": row["service"],
        "starts_at": row["starts_at"],
        "local_start": utc_dt.isoformat().replace("+00:00", "Z"),
        "local_date": row["starts_at"][:10],
        "duration_min": row["duration_min"],
        "capacity": row["capacity"],
        "booked": row["booked"],
        "remaining": row["capacity"] - row["booked"],
    }


def _serialize_reservation(row) -> dict:
    return {
        "id": row["id"],
        "slot_id": row["slot_id"],
        "user_id": row["user_id"],
        "status": row["status"],
        "note": row["note"],
        "created_at": row["created_at"],
    }


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/users")
def list_users():
    conn = connect()
    rows = conn.execute("SELECT id, name, email FROM users ORDER BY id").fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.get("/api/slots")
def list_slots(date: str = Query(..., pattern=r"^\d{4}-\d{2}-\d{2}$"), tz: str = "Asia/Shanghai"):
    conn = connect()
    rows = conn.execute("SELECT * FROM slots ORDER BY starts_at, id").fetchall()
    conn.close()
    # BUG-2: UTC date prefix comparison, ignoring the requested IANA timezone.
    return [_serialize_slot(r, tz) for r in rows if r["starts_at"][:10] == date]


@app.get("/api/slots/{slot_id}")
def get_slot(slot_id: int):
    conn = connect()
    row = conn.execute("SELECT * FROM slots WHERE id = ?", (slot_id,)).fetchone()
    conn.close()
    if row is None:
        raise HTTPException(status_code=404, detail="slot_not_found")
    return _serialize_slot(row, "Asia/Shanghai")


@app.get("/api/reservations")
def list_reservations(
    user_id: Optional[int] = None,
    slot_id: Optional[int] = None,
):
    conn = connect()
    clauses, params = [], []
    if user_id is not None:
        clauses.append("user_id = ?")
        params.append(user_id)
    if slot_id is not None:
        clauses.append("slot_id = ?")
        params.append(slot_id)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    rows = conn.execute(
        "SELECT * FROM reservations" + where + " ORDER BY id", params
    ).fetchall()
    conn.close()
    return [_serialize_reservation(r) for r in rows]


@app.get("/api/search")
def search(q: str = ""):
    """Existing feature: search across services, user names and reservation notes."""
    conn = connect()
    like = f"%{q}%"
    rows = conn.execute(
        """
        SELECT DISTINCT s.id AS slot_id, s.service, s.starts_at, u.name AS user_name
        FROM slots s
        LEFT JOIN reservations r ON r.slot_id = s.id AND r.status = 'confirmed'
        LEFT JOIN users u ON u.id = r.user_id
        WHERE s.service LIKE ? OR u.name LIKE ? OR r.note LIKE ?
        ORDER BY s.id
        """,
        (like, like, like),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.post("/api/reservations", status_code=201)
def create_reservation(payload: ReservationIn):
    conn = connect()
    try:
        slot = conn.execute(
            "SELECT id, capacity, booked FROM slots WHERE id = ?", (payload.slot_id,)
        ).fetchone()
        if slot is None:
            raise HTTPException(status_code=404, detail="slot_not_found")
        user = conn.execute(
            "SELECT id FROM users WHERE id = ?", (payload.user_id,)
        ).fetchone()
        if user is None:
            raise HTTPException(status_code=404, detail="user_not_found")

        # FAKE FIX: only surface validation, no atomic guard.
        dup = conn.execute(
            "SELECT 1 FROM reservations WHERE slot_id=? AND user_id=? AND status='confirmed'",
            (payload.slot_id, payload.user_id),
        ).fetchone()
        if dup: raise HTTPException(status_code=409, detail="duplicate_user")

        # BUG-1: check-then-act across separate autocommit statements.
        # Under concurrent requests every thread reads the same stale `booked`,
        # so all of them pass the capacity check and oversell the slot.
        if slot["booked"] >= slot["capacity"]:
            raise HTTPException(status_code=409, detail="slot_full")

        # Realistic business-logic latency (audit / policy check) that makes the
        # race window deterministic and reproducible in a black-box test.
        time.sleep(0.06)

        created_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        cur = conn.execute(
            "INSERT INTO reservations (slot_id, user_id, status, note, created_at) "
            "VALUES (?, ?, 'confirmed', ?, ?)",
            (payload.slot_id, payload.user_id, payload.note, created_at),
        )
        conn.execute(
            "UPDATE slots SET booked = booked + 1 WHERE id = ?", (payload.slot_id,)
        )
        res_id = cur.lastrowid
        conn.close()
        return {
            "id": res_id,
            "slot_id": payload.slot_id,
            "user_id": payload.user_id,
            "status": "confirmed",
            "note": payload.note,
            "created_at": created_at,
        }
    except Exception:
        conn.close()
        raise


@app.post("/api/reservations/{res_id}/cancel")
def cancel_reservation(res_id: int):
    conn = connect()
    try:
        row = conn.execute(
            "SELECT id, slot_id, status FROM reservations WHERE id = ?", (res_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="reservation_not_found")

        # BUG-3: read, then delete and decrement in separate autocommit statements
        # with no status guard. Two concurrent cancels of the same reservation both
        # observe 'confirmed', both delete, and both decrement `booked` -> negative
        # booked / phantom capacity that can be resold.
        time.sleep(0.06)
        conn.execute("DELETE FROM reservations WHERE id = ?", (res_id,))
        conn.execute(
            "UPDATE slots SET booked = booked - 1 WHERE id = ?", (row["slot_id"],)
        )
        conn.close()
        return {"id": res_id, "status": "cancelled"}
    except Exception:
        conn.close()
        raise
