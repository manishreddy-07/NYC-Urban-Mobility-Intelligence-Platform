# PostgreSQL and FastAPI service

## Architecture

```
Official Citi Bike ZIPs / archived weather / MTA Q1
   -> validated monthly SQLite marts + cohort/forecast artifacts
   -> transactional PostgreSQL COPY migration
   -> partitioned station-hour fact table, station dimension, daily aggregates
   -> FastAPI read-only analytics + trained prediction service
   -> local interactive dashboard and public static snapshot
```

### Storage and correctness
- PostgreSQL 16.2 was actually exercised locally. The station-hour table has 11 monthly range partitions; a composite primary key prevents duplicate station/local-hour rows, and an hour index supports range queries. The station metadata table includes the stable 100-station ML category mapping. Partition pruning and indexed access were verified using EXPLAIN.
- COPY uses bounded batches and transactional monthly replacement. `--resume` verifies the stored monthly audit/source hash and actual row/count totals before skipping an already committed partition. Per-month counts reconcile to the SQLite sources. Auxiliary tables reload transactionally. A session advisory lock serializes migrations.
- Source time fields in citywide trip analytics are local wall-clock timestamps. The ML cohort, archived weather, historical subway ridership and holdout predictions use UTC timestamp-with-time-zone keys. 200 cohort observations at the repeated DST hour remain unknown. Replay rejects windows with incomplete actual history.
- The source data has no accepted departures on February 23, 2026. Daily analytics return 334 calendar dates but only 333 observed daily aggregates; the missing record date has `departures: null, has_records: false`. Previous model training treated absent recorded station-hours as zero, so potential service/data outages are a limitation, not a claim of zero latent demand.
- All 43,931,556 accepted trips reconcile to 9,071,626 positive station-hour aggregates. No trip-level identifiers are stored. Other tables: 2,509 station IDs, 801,600 dense cohort rows (100 model stations), 8,040 weather records, 2,519 citywide subway context rows and 129,500 held-out predictions.
- API DB access uses a dedicated SELECT-only role, bound SQL parameters, date/pagination bounds and 5s statement timeout. No public authentication, rate limiting, HTTPS or production load testing yet.

## Start locally using Docker Compose
The full backend archive includes the SQLite marts and trained model, not original trip ZIPs or an environment-specific Postgres data directory. Extract the ZIP, enter nyc-mobility, copy .env.example to .env and choose two distinct URL-safe passwords. Then:

```bash
docker compose up --build
```

Initial migration may take several minutes. The PostgreSQL service is internal to the compose network; API binds to localhost port 8000. Swagger UI: http://127.0.0.1:8000/docs. Do not expose this demo publicly without production security/configuration. Docker Compose configuration is supplied but was not run in the current environment (Docker CLI unavailable); actual PostgreSQL migration and Uvicorn HTTP service were verified separately.

### Or use an existing PostgreSQL database
Install the minimal serving dependencies and supply your own owner connection string. Use a fresh dedicated database/schema.

```bash
python -m pip install -r requirements-service.txt
export DATABASE_URL='postgresql://OWNER:PASSWORD@127.0.0.1:5432/mobility'
python -m service.migrate --resume
```

As database owner, create a login reader role with a unique password and grant only schema usage and SELECT. Configure DATABASE_URL for that reader, then run:
```bash
uvicorn service.api:app --host 127.0.0.1 --port 8000
```

The migration must be run from repository root. To reproduce the local integration checks against the migrated database with a read-only connection:
```bash
python -m service.integration_check
```

## Endpoint reference
| Method | Route | Purpose |
|---|---|---|
| GET | /health | DB/model readiness |
| GET | /v1/summary | Dataset counts and coverage |
| GET | /v1/stations | Station browse, search, and model cohort filter |
| GET | /v1/analytics/daily | Citywide daily trips, explicit missing date |
| GET | /v1/analytics/station-hourly | Positive recorded station-hour aggregates |
| GET | /v1/analytics/weather | Archived weather forecast context |
| GET | /v1/analytics/subway | Historical citywide subway counts, Dec 17–Mar 31 only |
| GET | /v1/model | Selected model and evaluation metadata |
| GET | /v1/replay | Reconstruct one-hour-ahead prediction from stored prior counts and archived weather |
| POST | /v1/forecast | Caller supplies exactly 168 prior hourly counts and weather forecast |

Query date ranges are end-exclusive. Replay is restricted to valid October–November 2026 holdout samples. No target actual is used by the prediction model. Actual target and stored prediction in the response are evaluation-only fields. The POST endpoint accepts an offset-aware whole-hour timestamp, fixed-cohort station ID, 168 chronological counts (oldest to newest), and forecast temperature (°C), precipitation (mm), snowfall (cm), wind (km/h). It is not connected to a live weather or bike feed and cannot guarantee generalization outside training coverage.

### Example
```bash
curl http://127.0.0.1:8000/v1/summary
curl --get http://127.0.0.1:8000/v1/replay \
  --data-urlencode 'station_id=4395.07' \
  --data-urlencode 'target=2026-10-01T00:00:00-04:00'
```

OpenAPI JSON from the actual service is in results/openapi.json. The trained selected model is loaded once per worker. It has the same feature order and elapsed-time lag transformations as training. The full model benchmark remains in docs/ADVANCED.md. For training dependencies use requirements.txt; for API use requirements-service.txt.

## Executed verification
- 13 unit tests and 22 SQL/API integration checks passed; results in results/unit_tests.txt and results/api_integration.json.
- Real localhost Uvicorn HTTP requests to /health and /v1/summary passed (results/live_http_smoke.json). This is not a production latency benchmark.
- 10 historical replay samples reproduced stored model predictions with max absolute difference 0.0. Caller-supplied forecast produced the same result.
- Actual migrated counts and missing date are recorded in results/postgres_migration.json. Import timing reflects the final resumed verification, not total time for the initial import.
