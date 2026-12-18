# MONA architecture

## How a metric moves through MONA

1. The `collect_and_save` Celery task in `mona_core/tasks.py` queries
   Prometheus for CPU and RAM usage. It saves a `Metric` for an active
   device only when both values are available.
2. In `mona_core/ml.py`, `detect_anomalies` selects devices and determines
   the chunk size. It processes a single chunk inline or dispatches
   `detect_chunk` tasks.
3. `_detect_chunk` prepares historical data, runs MONA Hybrid, and saves
   anomalies. The database skips inserts that would duplicate a `metric_id`.
4. Handlers in `mona_core/routers/` serve data to the client. When changing
   a response, check `frontend/src/api.tsx` and the components that use
   the affected fields.

## Module boundaries

- Within `mona_core/`, `anomaly_core.py` prepares time series, `boosting.py`
  handles training and profiles, and `detection.py` detects anomalies.
  Pass data into these modules through function arguments.
- `ml.py` and `tasks.py` coordinate database operations and Celery tasks.
  `model_registry.py` manages the model registry and retrieves the active model.
- `mcp/main.py` assembles a separate application. Some tools, including those
  in `mcp/devices.py`, use database models and sessions directly. When changing
  the device model, check both the HTTP and MCP interfaces.

The [architecture test](tests/architecture/test_imports.py) checks the three
computation modules for direct, static imports of the infrastructure
dependencies listed in the test. It cannot detect dynamic imports or
dependencies introduced through other modules.

## Where to start

| Area | Code | Example tests |
| --- | --- | --- |
| HTTP API | `mona_core/main.py`, `mona_core/routers/`, `mona_core/schemas.py` | `tests/test_devices.py`, `tests/test_probes.py` |
| Authentication | `mona_core/security.py` | `tests/test_auth.py` |
| Data and migrations | `mona_core/db.py`, `alembic/` | `tests/test_profile_migration.py` |
| Background tasks | `mona_core/tasks.py`, `mona_core/ml.py` | `tests/test_tasks.py`, `tests/test_ml.py` |
| Anomaly detection | `mona_core/anomaly_core.py`, `mona_core/boosting.py`, `mona_core/detection.py` | `tests/test_anomaly_core.py` |

## Subsystem guides

- [Backend and access control](docs/architecture/backend.md)
- [Frontend and API errors](docs/architecture/frontend.md)
- [MONA Hybrid detection and training](docs/architecture/ml-pipeline.md)
- [Detector benchmark](benchmarks/README.md)
- [Containers, queues and deployment](docs/architecture/infrastructure.md)
- [MCP tools and authentication](docs/architecture/mcp.md)

The [runtime boundary tests](tests/architecture/test_boundaries.py) check the
model checksum and numeric format, reject a corrupted artifact and detect
direct imports of offline code in production services.
