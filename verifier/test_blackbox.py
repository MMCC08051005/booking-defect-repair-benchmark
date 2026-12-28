"""Independent black-box acceptance tests for the booking defect-repair task.

Judgement is based ONLY on:
  * concurrent HTTP requests and public API responses
  * final SQLite row/counter values (no source-code inspection)
  * frontend build + public behaviour-contract test exit code

No source-file parsing, no lock-type inspection, no DOM class-name checks.
Environment variables set by verify.py: VERIFY_API_URL, VERIFY_DB_PATH,
VERIFY_FRONTEND_DIR.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

API = os.environ["VERIFY_API_URL"]
DB = os.environ["VERIFY_DB_PATH"]
FRONTEND = os.environ["VERIFY_FRONTEND_DIR"]


@pytest.fixture(autouse=True)
def reset_state():
    conn = sqlite3.connect(DB)
    conn.execute("DELETE FROM reservations")
    conn.execute("UPDATE slots SET booked = 0")
    conn.commit()
    conn.close()
    yield


def db_counts(slot_id: int) -> tuple[int, int]:
    conn = sqlite3.connect(DB)
    rows = conn.execute(
        "SELECT COUNT(*) FROM reservations WHERE slot_id = ? AND status = 'confirmed'",
        (slot_id,),
    ).fetchone()[0]
    booked = conn.execute(
        "SELECT booked FROM slots WHERE id = ?", (slot_id,)
    ).fetchone()[0]
    conn.close()
    return rows, booked


def post_reservation(slot_id: int, user_id: int, note: str = "") -> int:
    with httpx.Client(timeout=20.0) as c:
        r = c.post(
            API + "/api/reservations",
            json={"slot_id": slot_id, "user_id": user_id, "note": note},
        )
        return r.status_code


def test_1_concurrent_reservation_no_oversell():
    """BUG-1: capacity=1 slot under 6 concurrent requests -> exactly 1 success."""
    with ThreadPoolExecutor(max_workers=6) as pool:
        codes = list(
            pool.map(lambda uid: post_reservation(1, uid), [1, 2, 3, 1, 2, 3])
        )
    assert codes.count(201) == 1, f"oversell or underbook: {codes}"
    assert codes.count(409) == 5, f"unexpected status mix: {codes}"
    rows, booked = db_counts(1)
    assert rows == 1 and booked == 1, f"db inconsistent: rows={rows}, booked={booked}"


def test_2_cancel_atomic_and_no_double_release():
    """BUG-3: concurrent duplicate cancel must release capacity exactly once."""
    assert post_reservation(4, 1) == 201
    with httpx.Client(timeout=20.0) as c:
        res_id = c.get(API + "/api/reservations", params={"slot_id": 4}).json()[0]["id"]

    def cancel_once():
        with httpx.Client(timeout=20.0) as client:
            return client.post(API + f"/api/reservations/{res_id}/cancel").status_code

    with ThreadPoolExecutor(max_workers=6) as pool:
        codes = list(pool.map(lambda _: cancel_once(), range(6)))
    assert codes.count(200) == 1, f"duplicate cancel succeeded: {codes}"
    assert codes.count(409) == 5, f"duplicate cancel not blocked: {codes}"
    rows, booked = db_counts(4)
    assert rows == 0 and booked == 0, f"double release: rows={rows}, booked={booked}"

    # Capacity must be genuinely reusable, and not oversellable afterwards.
    assert post_reservation(4, 2) == 201
    assert post_reservation(4, 3) == 409
    rows, booked = db_counts(4)
    assert rows == 1 and booked == 1


def test_3_timezone_day_boundary():
    """BUG-2: local calendar day must follow the requested IANA timezone."""
    with httpx.Client(timeout=20.0) as c:
        sh = c.get(API + "/api/slots", params={"date": "2026-12-31", "tz": "Asia/Shanghai"}).json()
        utc = c.get(API + "/api/slots", params={"date": "2026-12-31", "tz": "UTC"}).json()
        utc_prev = c.get(API + "/api/slots", params={"date": "2026-12-30", "tz": "UTC"}).json()
        ny = c.get(API + "/api/slots", params={"date": "2026-12-31", "tz": "America/New_York"}).json()

    assert {s["id"] for s in sh} == {1, 2, 3, 4, 5}, f"Shanghai 12-31: {[s['id'] for s in sh]}"
    assert all(s["local_date"] == "2026-12-31" for s in sh)
    assert {s["id"] for s in utc} == {3, 4, 5, 6}, f"UTC 12-31: {[s['id'] for s in utc]}"
    assert {s["id"] for s in utc_prev} == {1, 2}
    assert {s["id"] for s in ny} == {4, 5, 6}, f"New York 12-31: {[s['id'] for s in ny]}"
    assert sh[0]["local_start"].startswith("2026-12-31T00:00:00+08:00")


def test_4_existing_read_and_search_regression():
    """Existing features (calendar/users/records/search) must stay intact."""
    with httpx.Client(timeout=20.0) as c:
        assert c.get(API + "/api/health").json() == {"status": "ok"}
        users = c.get(API + "/api/users").json()
        assert len(users) == 3 and {u["id"] for u in users} == {1, 2, 3}
        assert c.get(API + "/api/slots/3").json()["capacity"] == 2
        assert c.get(API + "/api/slots/999").status_code == 404
        assert c.get(API + "/api/search", params={"q": "Legal"}).json()[0]["slot_id"] == 3

        assert post_reservation(3, 1, "urgent review") == 201
        recs = c.get(API + "/api/reservations", params={"slot_id": 3}).json()
        assert len(recs) == 1 and recs[0]["status"] == "confirmed"
        assert c.get(API + "/api/reservations", params={"user_id": 1}).json()[0]["note"] == "urgent review"
        assert c.get(API + "/api/search", params={"q": "urgent"}).json()[0]["user_name"] == "Alice Chen"


def test_5_frontend_build_and_optimistic_rollback():
    """BUG-4: frontend must build and roll back optimistic state on API failure."""
    npm = shutil.which("npm") or "npm.cmd"
    r = subprocess.run(
        [npm, "run", "verify:frontend"],
        cwd=FRONTEND,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert r.returncode == 0, f"frontend check failed:\n{r.stdout}\n{r.stderr}"
