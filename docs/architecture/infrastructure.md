# Infrastructure

The Dockerfiles under `docker/` build the API, Celery worker, MCP service and
React client. The Python service images copy the repository build context into
`/app`. A development bind mount can hide an omitted file in a built image.

Keep `models/ram_trend/ram_trend.npz` in the context. The worker resolves it
relative to `mona_core/detectors/boosting.py`. Exclude offline scripts, local model
outputs and benchmark inputs via `.dockerignore`. After changing packaging,
check a freshly built worker image from the repository root.

```sh
docker build -f docker/Dockerfile.celery -t mona-worker:check .
docker run --rm --network none mona-worker:check python -c "from mona_core.detectors.boosting import ram_tree; print(ram_tree()[0].shape)"
```

`mona_core/celery_conf.py` routes collection to `collect`. The `ml` queue
handles detection, training, [Custom Agent and webhook delivery](../../ConfigurationGuide.md#anomaly-integrations)
and [optional daily rotation](../../ConfigurationGuide.md#metric-history).
Check the worker arguments in the Helm templates if a queue stops draining.
Inspect the Beat deployment for scheduling problems.

`mona-chart/templates/` also contains the API, migration job, database, Redis,
Prometheus and service monitoring resources. Terraform entry points are in
`terraform/main.tf`. For validation commands see the [workflow](../workflow.md).
`make all` includes deployment and requires an explicit deployment request.

## Web access

The `react` image serves the SPA and proxies `/api/v1/*` through Caddy.
Compose selects host bindings from [web-ports.yml](../../docker/web-ports.yml).
[start.sh](../../docker/caddy/start.sh) validates the mode before loading the
[Caddyfile](../../docker/caddy/Caddyfile). Only the API and Caddy share the
`web` network. Uvicorn trusts Caddy's fixed address for the client IP and
scheme. Keep both IP assignments and `FORWARDED_ALLOW_IPS` in sync.

In Compose, `internal` persists its local CA in `caddy-data`. In kind, the
same image uses the `fastapi` service upstream and publishes HTTPS via
NodePort 30443. A prebound PVC and retained local PV map Caddy's `/data`
to the host directory `~/.mona/kind/caddy` through the control-plane node.
The HTTP modes use ephemeral storage and publish no TLS port. Development
uses the Vite proxy. See [web access](../../ConfigurationGuide.md#web-access)
for client trust and port settings.

## Anomaly alerts

The device Prometheus scrapes exporters and supplies CPU and RAM to the
collection worker. It can discover active devices through
`/api/prometheus/targets`. The Kubernetes monitoring stack runs a separate
Prometheus that scrapes FastAPI's `/metrics` every 15 seconds through the
[ServiceMonitor](../../mona-chart/templates/servicemonitor-fastapi.yaml).
Compose includes device collection and detection. To deliver alerts with
Compose, provide your own scrape job, alert rules and Alertmanager.

### Collector contract

The [collector](../../mona_core/routers/monitoring.py) reads the database
on each scrape. It selects episodes detected in the past three minutes
**or** confirmed in the past eight minutes, including the cutoff times.
The first window covers delayed processing. The second spans the detector's
7.5-minute merge interval plus one 30-second tick. The query uses
`detected_at` and `last_hit_at`, each indexed by
[the alerting migration](../../alembic/versions/14be367eaf90_anomaly_scrape_indexes.py).
If multiple rows qualify for a device, the latest opening wins, with the
highest ID breaking ties.

| Metric | Meaning |
| --- | --- |
| `mona_anomaly_active{device}` | One sample with value 1 per device with a qualifying episode. The series disappears when the window expires. |
| `mona_anomaly_reason_mean_percent{device,reason}` | Five-minute mean when the reason first appeared. The percentage is a sample value. Plain reasons without a mean use `NaN`. |
| `mona_anomaly_collection_success` | 1 for a successful query, including an empty result, and 0 for a database error. Each replica reports its own result. |

The collector splits distinct causes on ` | ` and extracts the trailing
`(5 min mean 97.3%)` from each one. Keep the [reason formatter](../../mona_core/detectors/detection.py),
collector and rule tests aligned when changing this format.

### Rules and delivery

The [Helm rules](../../mona-chart/templates/alerts.yaml) evaluate two conditions.

- **MonaAnomalyDetected** is critical. `max by (device) (mona_anomaly_active) == 1`
  combines replicas and fires on the first positive evaluation. Prometheus
  keeps it firing for one minute after the expression stops matching.
  The rule looks up reasons for the device, combines replicas by reason,
  sorts them and formats the means in `annotations.description`. A missing
  mean leaves the reason intact. Missing details produce `details unavailable`.
- **MonaAnomalyCollectorUnavailable** is a warning after one minute with
  no successful replica, including when the success metric is absent.
  Check FastAPI scrape targets, logs and PostgreSQL connectivity.

Each receiver can use `labels.device`, `annotations.summary` and
`annotations.description` without querying MONA. Different reasons do
not create different alert identities. Close openings may share an alert,
and a changed description alone may not trigger another message. Use the
episode history for a complete record.

The [default Alertmanager route](../../mona-chart/values.yaml) waits ten
seconds for a new group, checks for group changes every 20 seconds and
repeats unchanged alerts every 15 minutes. The Telegram template reports
`ALERT CLOSED` for a resolved anomaly. Expired evidence or a prolonged
scrape outage can also close the alert. Check current readings to confirm
recovery.

For verification, run `uv run --no-sync pytest -q tests/test_prometheus.py`
and `helm lint ./mona-chart`. The [Prometheus rule tests](../../tests/prometheus/alerts.test.yml)
include commands to render the rule group and exercise it with `promtool`.
These local tests do not send messages.
