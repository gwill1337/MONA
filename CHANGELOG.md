# CHANGELOG

All notable changes to this project will be documented in this file.

## [v2.0.0] - Unreleased
### Added
- frontend: Added fleet overview with median and 10th–90th percentile range for more than five devices.
- frontend: Added anomaly intervals and raw metric readings within ±5 minutes of anomalies and peaks.
- frontend: Added device search, status filters and pagination to the admin page.
- integrations: Added AI agents via MONA Bridge (Codex, Antigravity, Claude Code, OpenCode, GitHub Copilot, Cursor Agent) and OpenAI-compatible APIs with saved anomaly reports.
- integrations: Added outgoing webhooks with cooldowns and test delivery.
- mcp: Added API key management with expiration, revocation, last usage and write access controls.
- mcp: Added `get_anomaly_context`, `get_similar_anomalies` and `get_agent_reports`.
- backend: Added per-device detection checkpoints for restarts and late metric corrections.
- backend: Added optional daily metric rotation with AVG, MIN, MAX and COUNT at 03:00 UTC, disabled by default.
- backend: Added BRIN index on `metrics.timestamp`.
- monitoring: Added five-minute averages for anomaly reasons and `MonaAnomalyCollectorUnavailable` alert.
- infra: Added Caddy with three web access modes: `local`, `lan` and `internal` with HTTPS.
- benchmarks: Added synthetic CPU and RAM benchmarks for detection accuracy, delay and false positives.
- harness: Added AI coding agent instructions, architecture checks, development workflows and a unified Python check runner.

### Changed
- ml: Replaced Isolation Forest with MONA Hybrid using MONA Shape, MONA Trend and per-device MONA Adaptive GB after seven full days of history.
- ml: Enhanced detection of sustained CPU pressure, recurring workloads, recovery and high RAM baselines.
- ml: Updated manual training to accept 1.5–168 hours of history and exclude known anomalies and nearby high usage.
- ml: Grouped signals within 7.5 minutes into one episode and changed anomaly scoring to a 0–1 pressure scale.
- backend: Split metric collection and anomaly detection into separate Celery queues with ML worker autoscaling.
- backend: Optimized anomaly queries and device processing through batching.
- backend: Split SQLAlchemy models and Pydantic schemas into separate domain modules.
- frontend: Updated dashboard layout, model controls and training guidance.
- frontend: Updated metric charts to display archived averages, ranges and sample counts.
- frontend: Switched API requests to the same origin as the web UI.
- mcp: Added interval summaries to `get_device_metrics` and anomaly ID filtering to `get_mona_anomalies`.
- mcp: Enhanced `get_mona_health` with optional health probe details.
- monitoring: Grouped anomaly alerts by device and included reasons and five-minute averages in notifications.
- docs: Updated configuration, architecture, integrations and in-app documentation.

### Fixed
- backend: Fixed metric collection for unavailable devices and incomplete CPU/RAM pairs while preserving valid zeros.
- backend: Prevented authentication validation errors from exposing submitted credentials.
- ml: Fixed anomaly detection after late metric corrections and device re-registration.
- monitoring: Fixed anomaly alerts disappearing between Prometheus scrapes.
- frontend: Fixed dashboard date selector overflow and reload button shifts.
- frontend: Fixed white viewport gaps and disappearing mobile header while scrolling.

### Breaking changes
- ml: Removed Isolation Forest settings and archived previous manual models. Run `alembic upgrade head` before starting v2 workers.
- mcp: Existing and new API keys are read-only by default. Enable write access explicitly.
- infra: Published ports now bind to localhost by default. Configure `APP_MODE` and `APP_BIND` for LAN access.
- monitoring: Replaced `MonaMLAnomalyDetected` with `MonaAnomalyDetected` and moved anomaly reasons to `mona_anomaly_reason_mean_percent`.

## [v1.1.0] - 2026-12-7 - UI/UX minor update
### Added
- backend: Added Windows exporter support and custom device ports.
- infra: Added support for external Prometheus.
- frontend: Added a device port field and responsive sidebar.
- frontend: Added dashboard links for devices in auto mode.

### Changed
- frontend: Renamed "Custom" to "From/To" and displayed the time zone.

### Fix
- backend: New devices stay in auto mode until included in model training. Training skips devices with fewer than 30 usable samples.

## [v1.0.2] - 2026-11-17 - Backend Fix
### Fix
- mcp: Fixed mcp auth
- backend: Fixed logout typo

## [v1.0.1] - 2026-11-4 - MCP Fix
### Fix
- mcp: Fixed mcp

## [v1.0.0] - 2026-11-4 - First Release
### Added
- mcp: Added mcp with tools, resources and prompts.
- backend: Added endpoint to switch device status.
- backend: Added support for external postgres and redis.
- backend: Added tests for model and dashboard.
- backend: Added custom time selector to Dashboard endpoint.
- frontend: Added custom time selector for Dashboard page.
- frontend: Added button to switch device status.
- frontend: Added MCP and Documentation page.
- frontend: Added selection and store for trained models.

### Changed
- infra: Enhanced config files for terraform and docker-compose.
- backend: Enhanced training model.
- backend: Enhanced Dashboard endpoint.
- frontend: Redesigned the MONA.
- forntend: Fix url parsing for device selector.
- frontend: Fix Dashboard bug when after 12 am/pm metrics are displayed at the left side.

## [v0.7.0] - 2026-09-14 - Major update
### Added
- backend: Added API versioning except probes and prometheus endpoints.
- backend: Added return type annotations to API endpoints.
- backend: Added Pydantic schemes in response model for each enpoints except probes and prometheus endpoints.
- backend: Added formatter for HTTPExceptions like [MessageResponse]()
- backend: Added manual CRUD user for admins.
- backend: Added pagination for devices[GET] endpoint. 
- backend: Added redis to health probe.
- backend: Added CRUD for users.
- backend: Added `docker-compose.dev.yml` for development.
- backend: Added `docker-compose.prod.yml` as second way to setup MONA.
- bachend: Added logger.
- bachend: Added formatter for logger.
- frontend: Added page `userboard`.
- frontend: Added config with `API_URL` and `API_VERSION`.
- frontend: Added formatter for `status codes` and `error` into `apiFetch`.

### Changed
- backend: Moved to `uv sync` & `uv lock` from `pip install` in docker images.
- backend: Moved to `httpx2` from `requests`.
- frontend: Split Dashboard.tsx and DeviceAdmin.tsx to components.
- frontend: Split endpoints to folder routes on backend.
- frontend: Moved to axios from fetch.
- frontend: Moved API versioning to custom `apiFetch` on frontend.

## [v0.6.0] - 2026-07-28 - Security update
### Added
- Added limiter for login.
- Added config via pydantic-settings.
- Added security checks into CI pipeline.
- Added tests for limiter.

### Changed
- Changed docker images from docker hub to local

### Security
- Fixed a critical bug where sensitive values from `terraform.tfvars`
  were leaking into Docker image layers pushed to a registry.
  Affected credentials have been rotated.
- Enhanced security for IaC and docker images.

## [v0.5.0] - 2026-07-14
### Added
- Added Anomaly alerts with alertsmanager.
- Added DB migrations using alembic.
- Added port for prometheus(Cluster).

### Changed
- Upgraded to SQLAlchemy 2.0 (ML, Tasks).
- Changed port for prometheus(Monitoring devices), from localhost:30091 to localhost:30391.
- Cleared jobs for prometheus(Monitoring devices).


## [v0.4.0] - 2026-07-13
### Added
- Added AuthZ
- Added tests for API(AuthZ).
- Added validation to "[POST] /devices" for frontend and backend.
- Added support for multiple creating admins or users on startup. 

### Changed
Splited main.py to 3 files:
* security.py
* validators.py
* main.py



## [v0.3.0] - 2026-07-11
### Added
- Added tests for API, tasks, DB and ML.
- Added AuthN and sessions.
- Added login window for frontend.


## [v0.2.0] - 2026-07-10
### Added
- Added uv for dependencies

### Removed
- ruff.toml (Moved to pyproject.toml)
- pytest.ini (Moved to pyproject.toml)
- mypy.ini (Moved to pyproject.toml)


## [v0.1.0] - 2026-07-09

### Added
- Added Indexes to DB.
- Added tests with Pytest.
- Added test and MyPy checks into CI.
- Added Dockerignore.
- Added limit, cap and offset to some endpoints.

### Changed
- Upgraded to SQLAlchemy 2.0 (API, DB).
- Improved Docker images.
