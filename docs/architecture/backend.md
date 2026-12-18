# Backend

Start in `mona_core/main.py`. FastAPI registers the user, admin and auth routers
under `/api/v1`. The health router exposes `/health/live` and `/health/ready`
outside that prefix. Importing a router module registers its handlers, so check
the imports in `main.py` when adding a route.

## Changing an endpoint

1. Select the router in `mona_core/security.py`. User routes require a session
   cookie. Admin routes also check privileges. Keep the same authorization
   when adding another way to perform an operation.
2. Define the response in `mona_core/schemas.py`. Trace affected columns in
   `mona_core/db.py` and migrations under `alembic/`.
3. Check the client, any direct database consumers in MCP, and error handling.
   FastAPI's custom HTTP exception handler returns a status and message.

The liveness probe returns a process response without touching storage.
Readiness checks the database and Redis and reports 503 when either check
fails. Preserve that distinction when changing startup or dependencies.

Run `uv run --no-sync pytest -q tests/test_auth.py tests/test_devices.py tests/test_probes.py`.
For database changes also run the relevant migration tests. The SQLite test
fixtures cannot establish PostgreSQL compatibility for every query.
