# Booking Defect-Repair Benchmark

A self-contained FastAPI + SQLite + React/Vite/TS defect-repair task with an
independent black-box verifier, two distinct reference solutions, and three
sets of real execution logs.

- `TASK.md` — task brief, failure symptoms, reproduction steps, API contract
- `workspace/` — initial workspace containing 4 reproducible bugs + seed data + one-command start
- `solution/` — reference solution A (IMMEDIATE transaction + ZoneInfo), `ROOT-CAUSE.md`, `REFACTOR-DIFF.patch`
- `solution/variant-unique/` — independent correct solution B (atomic conditional UPDATE + DB CHECK)
- `verifier/` — black-box pytest suite + runner (HTTP / SQLite final counts / frontend build & behaviour)
- `logs/` — raw execution logs for: initial FAIL, fake-fix / test-evasion FAIL, valid solutions PASS
- `LICENSE`, `LICENSE-AND-PROVENANCE.md` — MIT covering AI training/evaluation/rewriting; 100% synthetic

## Quick start (initial buggy workspace)
```bat
workspace\start.bat
```
Backend: `http://127.0.0.1:8000` · Frontend: `http://127.0.0.1:5173`

## Verify any candidate implementation
```bash
python verifier/verify.py --backend <dir-with-app.py> --frontend <dir-with-package.json> \
  --tag <label> --log logs/<label>.log
```

## Recorded 3-group black-box results (real commands, raw pytest output, exit codes)
| Group | Log | Result |
|---|---|---|
| 1. Initial buggy workspace | `logs/01-buggy-FAIL.log` | 4 failed, 1 passed (exit 1) — BUG-1/2/3/4 all reproduced; existing read features pass |
| 2. Fake fixes / test evasion | `logs/02-fake-fixes-FAIL.log` | 4 variants, all exit 1: surface-only 4F/1P, hardcoded-lock 5F, skip-timezone 1F/4P, break-old-api 1F/4P |
| 3. Valid solutions (two distinct designs) | `logs/03-valid-solution-A-PASS.log`, `logs/03-valid-solution-B-PASS.log` | 5 passed (exit 0) each — A: IMMEDIATE transaction, B: atomic conditional UPDATE + DB CHECK |

Environment: Windows / Python 3.13.14 / pytest 9.2.0 / FastAPI 0.169.1 / Uvicorn 0.58.0 /
httpx 0.29.0 / Node v22.23.4 / npm 10.9.9. Install backend + verifier deps with
`pip install -r workspace/backend/requirements.txt -r verifier/requirements.txt` and
frontend deps with `npm install` in the chosen frontend directory.
