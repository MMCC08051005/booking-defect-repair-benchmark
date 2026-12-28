"""Black-box verifier runner for the booking defect-repair task.

Usage:
  python verifier/verify.py --backend workspace/backend --frontend workspace/frontend \
      --tag buggy --log logs/01-buggy-FAIL.log

Starts the target backend as a subprocess against a disposable SQLite database,
runs the independent pytest suite from verifier/test_blackbox.py, captures the
raw command output into --log, and exits with pytest's exit code.
The verifier never imports the target's source code.
"""

from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", required=True, help="Directory containing app.py and db.py")
    ap.add_argument("--frontend", required=True, help="Directory containing package.json")
    ap.add_argument("--tag", required=True)
    ap.add_argument("--log", required=True)
    args = ap.parse_args()

    backend = Path(args.backend).resolve()
    frontend = Path(args.frontend).resolve()
    log_path = Path(args.log).resolve()
    log_path.parent.mkdir(parents=True, exist_ok=True)

    port = free_port()
    api_url = f"http://127.0.0.1:{port}"
    tmp_db = Path(tempfile.gettempdir()) / f"booking_verify_{os.getpid()}_{port}.sqlite3"
    if tmp_db.exists():
        tmp_db.unlink()

    env = os.environ.copy()
    env["BOOKING_DB"] = str(tmp_db)
    env["VERIFY_API_URL"] = api_url
    env["VERIFY_DB_PATH"] = str(tmp_db)
    env["VERIFY_FRONTEND_DIR"] = str(frontend)
    env["PYTHONUNBUFFERED"] = "1"

    backend_log = log_path.with_suffix(".server.log")
    lines: list[str] = []
    lines.append(f"=== [{args.tag}] target backend: {backend}")
    lines.append(f"=== [{args.tag}] target frontend: {frontend}")
    lines.append(f"=== [{args.tag}] env: Windows / Python {sys.version.split()[0]} / Node v22.23.4 / npm 10.9.9")
    lines.append(f"=== [{args.tag}] command: python -m uvicorn app:app --host 127.0.0.1 --port {port}")
    lines.append(f"=== [{args.tag}] verify command: python -m pytest -v -s {ROOT / 'verifier' / 'test_blackbox.py'}")

    with open(backend_log, "w", encoding="utf-8") as srv_out:
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=str(backend),
            env=env,
            stdout=srv_out,
            stderr=subprocess.STDOUT,
        )
        try:
            ready = False
            for _ in range(80):
                if proc.poll() is not None:
                    lines.append("!!! backend process exited before ready")
                    lines.append(backend_log.read_text(encoding="utf-8", errors="replace")[-4000:])
                    break
                try:
                    r = httpx.get(api_url + "/api/health", timeout=0.5)
                    if r.status_code == 200:
                        ready = True
                        break
                except Exception:
                    time.sleep(0.15)
            lines.append(f"=== [{args.tag}] backend health ready: {ready}")
            if ready:
                res = subprocess.run(
                    [sys.executable, "-m", "pytest", "-v", "-s", str(ROOT / "verifier" / "test_blackbox.py")],
                    cwd=str(ROOT),
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=600,
                )
                lines.append(res.stdout)
                if res.stderr:
                    lines.append(res.stderr)
                lines.append(f"=== [{args.tag}] pytest exit code: {res.returncode}")
                code = res.returncode
            else:
                code = 2
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
            if tmp_db.exists():
                tmp_db.unlink()

    output = "\n".join(lines)
    log_path.write_text(output, encoding="utf-8")
    print(output)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
