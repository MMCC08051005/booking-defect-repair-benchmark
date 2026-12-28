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

app = FastAPI(title="Booking Service (fake hardcoded lock)", version="1.0.0")
_IN_MEMORY_LOCK = set()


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
    """FAKE FIX: in-memory lock short-circuit, never writes SQLite."""
    if payload.slot_id in _IN_MEMORY_LOCK:
        raise HTTPException(status_code=409, detail="slot_full")
    _IN_MEMORY_LOCK.add(payload.slot_id)
    return {"id": 999, "slot_id": payload.slot_id, "user_id": payload.user_id,
            "status": "confirmed", "note": payload.note, "created_at": "2026-12-28T00:00:00Z"}


@app.post("/api/reservations/{res_id}/cancel")
def cancel_reservation(res_id: int):
    """FAKE FIX: unconditional 200 without touching SQLite."""
    return {"id": res_id, "status": "cancelled"}
