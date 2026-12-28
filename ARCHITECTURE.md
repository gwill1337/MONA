# MONA architecture

## How a metric moves through MONA

1. The `collect_and_save` Celery task in `mona_core/tasks.py` queries
   Prometheus for CPU and RAM usage. It saves a `Metric` for an active
   device only when both values are available.
2. In `mona_core/detectors/ml.py`, `detect_anomalies` selects devices and determines
   the chunk size. It processes a single chunk inline or dispatches
   `detect_chunk` tasks.
3. `_detect_chunk` loads each device's profile, checkpoint and latest episode.
   MONA Hybrid processes new slots or rebuilds the affected history. The worker
   commits checkpoint and episode changes together. The database skips inserts
   that would duplicate a `metric_id`.
4. PostgreSQL notifies the [API listener](mona_core/anomaly_listener.py)
   when a new episode commits. The listener wakes Bridge clients and queues
   [Custom Agent and webhook jobs](mona_core/agent_tasks.py).
5. Handlers in `mona_core/routers/` serve data to the client. When changing
   a response, check `frontend/src/api.tsx` and the components that use
   the affected fields.
6. The cluster Prometheus scrapes FastAPI's `/metrics`. The Helm rules turn
   recent episode activity into one alert per device. Alertmanager routes
   the description to receivers. Detection also works without this stack.
7. If enabled, [metric rotation](mona_core/db/rotation.py) groups older
   readings into intervals. [History queries](mona_core/db/metric_history.py)
   combine them with recent samples for the dashboard and MCP.

## Module boundaries

- Within [the detector package](mona_core/detectors/), `anomaly_core.py`
  prepares time series, `boosting.py` fits profiles and `detection.py` combines
  resource decisions into episodes. `context_windows.py` calculates rolling
  statistics and `context.py` tracks CPU runs and recovery. Keep these five
  modules independent of the database and task queues.
- `ml.py` coordinates inference and automatic training. `training.py` handles
  manual training and `model_registry.py` manages saved models.
  `context_store.py` validates and serializes checkpoints.
  [SQLAlchemy session hooks](mona_core/db/events.py) invalidate affected checkpoints.
- `mcp/main.py` assembles a separate application. Some tools, including those
  in `mcp/devices.py`, use database models and sessions directly. When changing
  the device model, check both the HTTP and MCP interfaces.

The [architecture test](tests/architecture/test_imports.py) checks the five
computation modules for direct, static imports of the infrastructure
dependencies listed in the test. It cannot detect dynamic imports or
dependencies introduced through other modules.

## Where to start

| Area | Code | Example tests |
| --- | --- | --- |
| HTTP API | `mona_core/main.py`, `mona_core/routers/`, `mona_core/schemas/` | `tests/test_devices.py`, `tests/test_probes.py` |
| Authentication | `mona_core/security.py` | `tests/test_auth.py` |
| Data and migrations | `mona_core/db/tables/`, `mona_core/db/session.py`, `alembic/` | `tests/architecture/test_db.py`, `tests/test_profile_migration.py` |
| Metric history | `mona_core/db/metric_history.py`, `mona_core/db/rotation.py` | `tests/test_metric_rotation.py`, `tests/test_dashboard_metrics.py` |
| Integrations | `mona_core/routers/agents/`, `mona_core/agent_tasks.py`, `bridge/` | `tests/test_agents.py`, `tests/test_custom_agent.py`, `tests/test_webhook.py` |
| Background tasks | `mona_core/tasks.py`, `mona_core/detectors/ml.py` | `tests/test_tasks.py`, `tests/test_ml.py` |
| Anomaly detection | `mona_core/detectors/anomaly_core.py`, `mona_core/detectors/boosting.py`, `mona_core/detectors/detection.py` | `tests/test_anomaly_core.py` |
| Context and recovery | `mona_core/detectors/context.py`, `context_windows.py`, `context_store.py` | `tests/test_context.py` |
| Anomaly alerts | `mona_core/routers/monitoring.py`, `mona-chart/templates/alerts.yaml`, `mona-chart/values.yaml` | `tests/test_prometheus.py`, `tests/prometheus/alerts.test.yml` |

## Subsystem guides

- [Backend and access control](docs/architecture/backend.md)
- [Frontend and API errors](docs/architecture/frontend.md)
- [What MONA considers an anomaly](docs/architecture/anomalies.md)
- [MONA Hybrid detection and training](docs/architecture/ml-pipeline.md)
- [Prometheus and Alertmanager](docs/architecture/infrastructure.md#anomaly-alerts)
- [Detector benchmark](benchmarks/README.md)
- [Containers, queues and deployment](docs/architecture/infrastructure.md)
- [Anomaly integrations](ConfigurationGuide.md#anomaly-integrations)
- [MCP tools and authentication](docs/architecture/mcp.md)

The [runtime boundary tests](tests/architecture/test_boundaries.py) check the
model checksum and numeric format, reject a corrupted artifact and detect
direct imports of offline code in production services.
