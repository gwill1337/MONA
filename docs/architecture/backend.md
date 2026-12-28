# Backend

Start in `mona_core/main.py`. FastAPI registers the user, admin and auth routers
under `/api/v1`. The health router exposes `/health/live` and `/health/ready`
outside that prefix. Importing a router module registers its handlers, so check
the imports in `main.py` when adding a route.

## Changing an endpoint

1. Select the router in `mona_core/security.py`. User routes require a session
   cookie. Admin routes also check privileges. Keep the same authorization
   when adding another way to perform an operation.
2. Define the response in `mona_core/schemas/`. Trace affected columns in
   `mona_core/db/tables/` and migrations under `alembic/`.
3. Check the client, any direct database consumers in MCP, and error handling.
   FastAPI's custom HTTP exception handler returns a status and message.

The liveness probe returns a process response without touching storage.
Readiness checks the database and Redis and reports 503 when either check
fails. Preserve that distinction when changing startup or dependencies.

Run `uv run --no-sync pytest -q tests/test_auth.py tests/test_devices.py tests/test_probes.py`.
For database changes also run the relevant migration tests. The SQLite test
fixtures cannot establish PostgreSQL compatibility for every query.

## Database models and sessions

Define models in [db/tables](../../mona_core/db/tables/) using the shared
`Base` from `mona_core.db.base`. Import and export each new model in
[tables/__init__.py](../../mona_core/db/tables/__init__.py).
[Alembic](../../alembic/env.py) imports that package before inspecting
`Base.metadata`. Update [the table registry test](../../tests/architecture/test_db.py)
and inspect the generated migration before applying it.

Import `SessionLocal` from `mona_core.db.session` for application sessions.
It registers the [checkpoint invalidation hook](../../mona_core/db/events.py).
See [late data and device identity](ml-pipeline.md#late-data-and-device-identity)
before changing the metric write path.

## Device and dashboard queries

`GET /api/v1/devices` accepts `search` for name or IP, `is_active` for status
and `limit` and `offset` for pagination. Without `include_meta=true` the
response is a list. With it, `items` contains the page and `filtered_total`
counts matching devices. The `total`, `active` and `inactive` counts cover
all devices.

`POST /api/v1/dashboard/view` returns individual series for up to five
devices and a fleet overview for larger selections. For a selected interval,
`POST /api/v1/dashboard/anomaly-log` returns the newest 100 openings and the
total number of matches. Both endpoints accept a signed-in user session.

## Metric history

See [metric history settings](../../ConfigurationGuide.md#metric-history)
for the schedule and storage policy. `mona_core/db/rotation.py` holds the
worker task. It uses the same device locks as the detector and marks retained
foreign-key targets with `metrics.archived`. The detector still finds its
original first sample. The API and MCP use `mona_core/db/metric_history.py`
to combine unarchived samples with stored intervals in one SQL query.

For `/api/v1/db-metrics`, pass both `next_cursor` and `next_cursor_id`
back as `before` and `before_id`. The latter is a signed pagination key.
An archive row has `id: null`, a UTC start and `interval_seconds`.
Time filters select intervals by start. CPU and RAM hold the means.
Use `sample_count` for weighting and the `_min` and `_max` fields for
the range. The timestamp of an interval cannot locate its peak.
The anomaly inspector requests `raw_only=true` to see retained samples
with real IDs and exact timestamps, including archived references.

To run the rotation integration tests, set `MONA_TEST_POSTGRES_URL` to
a disposable PostgreSQL 16 database and run
`uv run --no-sync pytest -q tests/test_metric_rotation.py`. Each PostgreSQL
case creates and drops its own schema.
