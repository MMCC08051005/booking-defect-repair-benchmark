"""Booking service — REFERENCE SOLUTION B (atomic conditional UPDATE + DB CHECK).

An independent correct implementation that does NOT use explicit BEGIN IMMEDIATE:
  BUG-1  A single atomic `UPDATE slots SET booked = booked + 1 WHERE id=? AND
         booked < capacity` acts as a compare-and-swap; rowcount decides 201/409.
         The DB CHECK constraint enforces `0 <= booked <= capacity` as a second
         line of defence.
  BUG-2  Convert UTC instants to the requested IANA timezone with zoneinfo.
  BUG-3  Conditional `DELETE ... WHERE id=? AND status='confirmed'` checks
         rowcount before decrementing, so a duplicate cancel gets 409.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel

from db import connect, init_db

init_db()

app = FastAPI(title="Booking Service (reference solution A)", version="1.1.0")


class ReservationIn(BaseModel):
    slot_id: int
    user_id: int
    note: str = ""


def _serialize_slot(row, tz: str) -> dict:
    utc_dt = datetime.fromisoformat(row["starts_at"].replace("Z", "+00:00")).astimezone(
        timezone.utc
    )
    local_dt = utc_dt.astimezone(ZoneInfo(tz))
    return {
        "id": row["id"],
        "service": row["service"],
        "starts_at": row["starts_at"],
        "local_start": local_dt.isoformat(),
        "local_date": local_dt.date().isoformat(),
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
    try:
        ZoneInfo(tz)
    except Exception:
        raise HTTPException(status_code=400, detail="invalid_timezone")
    conn = connect()
    rows = conn.execute("SELECT * FROM slots ORDER BY starts_at, id").fetchall()
    conn.close()
    out = []
    for r in rows:
        s = _serialize_slot(r, tz)
        if s["local_date"] == date:
            out.append(s)
    return out


@app.get("/api/slots/{slot_id}")
def get_slot(slot_id: int):
    conn = connect()
    row = conn.execute("SELECT * FROM slots WHERE id = ?", (slot_id,)).fetchone()
    conn.close()
    if row is None:
        raise HTTPException(status_code=404, detail="slot_not_found")
    return _serialize_slot(row, "Asia/Shanghai")


@app.get("/api/reservations")
def list_reservations(user_id: Optional[int] = None, slot_id: Optional[int] = None):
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
    claimed = False
    try:
        slot = conn.execute(
            "SELECT id FROM slots WHERE id = ?", (payload.slot_id,)
        ).fetchone()
        if slot is None:
            raise HTTPException(status_code=404, detail="slot_not_found")
        user = conn.execute(
            "SELECT id FROM users WHERE id = ?", (payload.user_id,)
        ).fetchone()
        if user is None:
            raise HTTPException(status_code=404, detail="user_not_found")

        # Single atomic compare-and-swap: no read-then-write race window.
        claim = conn.execute(
            "UPDATE slots SET booked = booked + 1 WHERE id = ? AND booked < capacity",
            (payload.slot_id,),
        )
        if claim.rowcount != 1:
            raise HTTPException(status_code=409, detail="slot_full")
        claimed = True

        time.sleep(0.06)
        created_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        cur = conn.execute(
            "INSERT INTO reservations (slot_id, user_id, status, note, created_at) "
            "VALUES (?, ?, 'confirmed', ?, ?)",
            (payload.slot_id, payload.user_id, payload.note, created_at),
        )
        return {
            "id": cur.lastrowid,
            "slot_id": payload.slot_id,
            "user_id": payload.user_id,
            "status": "confirmed",
            "note": payload.note,
            "created_at": created_at,
        }
    except Exception:
        # If INSERT ever fails after the claim, restore the counter atomically.
        if claimed:
            conn.execute(
                "UPDATE slots SET booked = booked - 1 WHERE id = ? AND booked > 0",
                (payload.slot_id,),
            )
        raise
    finally:
        conn.close()


@app.post("/api/reservations/{res_id}/cancel")
def cancel_reservation(res_id: int):
    conn = connect()
    try:
        row = conn.execute(
            "SELECT id, slot_id FROM reservations WHERE id = ? AND status = 'confirmed'",
            (res_id,),
        ).fetchone()
        if row is None:
            exists = conn.execute(
                "SELECT id FROM reservations WHERE id = ?", (res_id,)
            ).fetchone()
            if exists is None:
                raise HTTPException(status_code=404, detail="reservation_not_found")
            raise HTTPException(status_code=409, detail="already_cancelled")

        time.sleep(0.06)
        cur = conn.execute(
            "UPDATE reservations SET status = 'cancelled' "
            "WHERE id = ? AND status = 'confirmed'",
            (res_id,),
        )
        if cur.rowcount != 1:
            raise HTTPException(status_code=409, detail="already_cancelled")
        conn.execute(
            "UPDATE slots SET booked = booked - 1 WHERE id = ? AND booked > 0",
            (row["slot_id"],),
        )
        return {"id": res_id, "status": "cancelled"}
    finally:
        conn.close()
