# License and Provenance

## License
All files in this repository (code, schemas, seed data, documentation, tests
and logs) are released under the **MIT License** (see `LICENSE`).

The MIT grant explicitly covers **AI model training, evaluation, and derivative
rewriting/adaptation** by any party, including automated grading systems.

## Origin
- 100% original, synthetic benchmark authored specifically for this task.
- No real production data, no customer records, no credentials, no API keys,
  no third-party proprietary assets.
- All names (`Alice Chen`, `Bob Lin`, `Carol Wu`), emails (`@example.test`),
  services and timestamps are synthetic placeholders.
- The SQLite database is generated deterministically from `db.py` seed rows.

## Third-party dependencies (MIT / BSD / Apache-2.0, installed via pip / npm)
| Component | License | Role |
|---|---|---|
| Python 3.13 stdlib (`sqlite3`, `zoneinfo`, `concurrent.futures`) | PSF | storage, timezone, concurrency |
| FastAPI | MIT | HTTP API |
| Uvicorn | BSD-3-Clause | ASGI server |
| Pydantic | MIT | request validation |
| pytest | MIT | independent verifier |
| httpx | BSD-3-Clause | HTTP client in verifier |
| React / React DOM | MIT | frontend UI |
| Vite / TypeScript | MIT / Apache-2.0 | frontend build & typecheck |

No external service, paid API, cloud database, or network data source is required.
