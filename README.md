<h1 align="center">MONA - Monitor & Analytics Platform</h1>

<p align="center">
  <a href="https://github.com/gwill1337/MONA/releases"><img alt="Release" src="https://img.shields.io/github/v/release/gwill1337/MONA?style=flat-square&labelColor=1f2328&color=2f81f7"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/github/license/gwill1337/MONA?style=flat-square&labelColor=1f2328&color=3fb950"></a>
  <a href="https://github.com/gwill1337/MONA/actions"><img alt="CI status" src="https://img.shields.io/github/check-runs/gwill1337/MONA/main?style=flat-square&labelColor=1f2328&label=CI"></a>
  <a href="https://github.com/gwill1337/MONA/stargazers"><img alt="GitHub stars" src="https://img.shields.io/github/stars/gwill1337/MONA?style=flat-square&labelColor=1f2328&color=d29922"></a>
  <img alt="MCP server built in" src="https://img.shields.io/badge/MCP-built--in-8957e5?style=flat-square&labelColor=1f2328">
</p>

<p align="center">
  <img alt="Tech stack: Python, FastAPI, React, TypeScript, Tailwind, PostgreSQL, Redis, Docker, Kubernetes, Terraform, Prometheus, Grafana" src="https://skillicons.dev/icons?i=py,fastapi,react,ts,tailwind,postgres,redis,docker,kubernetes,terraform,prometheus,grafana&perline=12">
</p>

<h3 align="center">Open-source, self-hosted monitoring with Prometheus, MONA Hybrid anomaly detection, an MCP server and native AI integrations</h3>

<p align="center">
  <a href="https://mona-eliseyar.vercel.app/">Website</a> ·
  <a href="https://mona-eliseyar.vercel.app/demo">Live demo</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="#usage">Usage</a> ·
  <a href="#api-endpoints">API</a> ·
  <a href="#comparison-with-similar-monitoring-platforms-and-tools">Comparison</a> ·
  <a href="#how-anomaly-detection-works">Detection</a> ·
  <a href="#mona-hybrid-benchmarks">Benchmarks</a> ·
  <a href="#anomaly-integrations">Integrations</a> ·
  <a href="#mcp-server-for-ai-agents">MCP</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#faq">FAQ</a>
</p>

## About

MONA is an open-source monitoring platform for Linux and Windows machines. It reads CPU and RAM usage from Prometheus every 30 seconds. **MONA Hybrid** groups signs of sustained pressure into episodes. Each episode shows which resource triggered detection, when it happened and how the load changed.

- **Dashboard** shows individual devices and fleet trends. Select an episode to inspect the readings around it.
- **Integrations** can send new episodes to a local AI agent through MONA Bridge, an OpenAI-compatible model or a webhook. Read saved analyses in **Agent Reports**.
- **MCP** lets AI clients query metrics, compare episodes and read reports. Write access is optional.

Run MONA with Docker Compose or on Kubernetes with kind, Terraform and Helm. Both deployments can collect device metrics through the bundled Prometheus server or [your own instance](ConfigurationGuide.md#external-postgres-redis-and-prometheus).

![MONA dashboard with CPU and RAM charts per device and detected anomalies](https://github.com/gwill1337/Images/raw/main/MONA/MONA_dashboard_v2.gif)

## Quick Start

### Terraform

1. Ensure [**Docker Desktop**](https://www.docker.com/products/docker-desktop/), [**kind**](https://github.com/kubernetes-sigs/kind), [**helm**](https://helm.sh/) and [**Terraform**](https://developer.hashicorp.com/terraform/install) are installed.
2. On the device you want to monitor, set up [Node Exporter](https://github.com/prometheus/node_exporter) on port `9100` or [Windows Exporter](https://github.com/prometheus-community/windows_exporter) on port `9182`.
3. Clone the repository and open the project folder.

   ```bash
   git clone https://github.com/gwill1337/MONA.git
   cd MONA
   ```

4. Copy `terraform.tfvars.example` to `terraform.tfvars` in the `terraform` folder. Set the account and Grafana passwords as shown in the [configuration guide](ConfigurationGuide.md#terraform).

   **For Bash (Linux)**

   ```bash
   cp terraform/terraform.tfvars.example terraform/terraform.tfvars
   ```

   **For PowerShell (Windows)**

   ```powershell
   Copy-Item terraform/terraform.tfvars.example terraform/terraform.tfvars
   ```

5. Run the deployment script from the repository root. Both scripts run `terraform apply -auto-approve`.

   **For Bash (Linux)**

   ```bash
   make all
   ```

   **For PowerShell (Windows)**

   ```powershell
   .\deploy.ps1 -All
   ```

*For manual deployment, build the images with `make build` or `.\deploy.ps1 -Build`, then run `terraform init` and `terraform apply` in the `terraform` folder.*

### Docker Compose (without Grafana and Alertmanager)

1. Ensure [**Docker Desktop**](https://www.docker.com/products/docker-desktop/) is installed.
2. On the device you want to monitor, set up [Node Exporter](https://github.com/prometheus/node_exporter) on port `9100` or [Windows Exporter](https://github.com/prometheus-community/windows_exporter) on port `9182`.
3. Clone the repository and open the project folder.

   ```bash
   git clone https://github.com/gwill1337/MONA.git
   cd MONA
   ```

4. Copy `env.example` to `.env` and set `POSTGRES_PASSWORD` and `ADMIN_PASSWORDS`.

   **For Bash (Linux)**

   ```bash
   cp env.example .env
   ```

   **For PowerShell (Windows)**

   ```powershell
   Copy-Item env.example .env
   ```

5. Start MONA with `docker-compose.prod.yml`.

   ```bash
   docker compose -p mona-prod --env-file .env -f docker-compose.prod.yml up -d --build
   ```

*Docker Compose includes Prometheus for device metrics. Grafana, cluster Prometheus and Alertmanager are available with the Kubernetes deployment.*

## Usage

1. Open [MONA](http://localhost:30081/) on the host and sign in with an administrator account from your configuration.
2. Choose **Add device** and enter a unique name, IP address and exporter port. Skip this step for devices already listed in your configuration.
3. Check that the device is **UP** in [Prometheus targets](http://localhost:30391/targets). Open the [Dashboard](http://localhost:30081/dashboard) and select it to see CPU and RAM. MONA saves a reading only when both values are available.
4. To act on new episodes, configure an [integration](#anomaly-integrations) or connect an [MCP client](#mcp-server-for-ai-agents).

The collector restores missing devices from `EXPORTERS` or `exporters` on its next run. Remove an entry from the configuration before deleting that device permanently.

![MONA admin panel for devices and users](https://github.com/gwill1337/Images/raw/main/MONA/MONA_admin_v2.gif)

### Service URLs

The default deployment binds these ports to loopback. For LAN access over HTTPS, follow the instructions for [Compose](ConfigurationGuide.md#web-access) or [kind](ConfigurationGuide.md#web-access-with-kind). Only the web interface and its `/api/v1` proxy are shared.

| Service | URL | Notes |
|---|---|---|
| Admin panel | `localhost:30081` | User `admin`, password from `terraform.tfvars` or `.env` |
| Dashboards / userboard | `localhost:30081/dashboard`, `/userboard` | |
| Integrations | `localhost:30081/integrations` | Configure agents and webhooks |
| Agent Reports | `localhost:30081/integrations/reports` | Review saved analyses |
| MCP page | `localhost:30081/mcp` | Manage API keys and write access |
| Docs | `localhost:30081/docs` | |
| REST API (Swagger) | `localhost:30080/docs` | |
| MCP server (SSE) | `localhost:30082/sse` | |
| Grafana | `localhost:30300` | Kubernetes only. User `admin`, password from `terraform.tfvars` |
| Prometheus (devices) | `localhost:30391` | |
| Prometheus (cluster) | `localhost:30091` | Kubernetes only |

### API endpoints

The web app sends requests to `/api/v1` through Caddy. For direct access, use `http://localhost:30080/api/v1`. Sign in with `POST /auth/login` and keep the session cookie for protected requests. See [Authentication](#authentication) for roles.

<details>
<summary><b>REST endpoints by task</b></summary>

All paths in this table are relative to `/api/v1`. [Swagger UI](http://localhost:30080/docs) lists the request bodies and response schemas.

| Task | Method | Path |
| --- | --- | --- |
| Sign in or out | POST | `/auth/login`, `/auth/logout` |
| Check session | GET | `/auth/me` |
| List or add devices | GET, POST | `/devices` |
| Toggle collection | PATCH | `/devices/{device_id}/status` |
| Remove a device | DELETE | `/devices/{device_id}` |
| Get dashboard data | GET | `/dashboard` |
| Show selected devices or fleet statistics | POST | `/dashboard/view` |
| Filter the anomaly log by device and time | POST | `/dashboard/anomaly-log` |
| Read episodes or metric history | GET | `/anomalies`, `/db-metrics` |
| Inspect the active model or list saved models | GET | `/model-info`, `/models` |
| Start training | POST | `/train` |
| Check task status | GET | `/task-status/{task_id}` |
| Activate a model or return to Auto | POST | `/models/{model_id}/activate`, `/models/deactivate` |
| Delete one or all manual models | DELETE | `/models/{model_id}`, `/model` |
| List or create integrations | GET, POST | `/integrations/agents` |
| Read, edit or remove an integration | GET, PATCH, DELETE | `/integrations/agents/{agent_id}` |
| Wait for a new episode | GET | `/integrations/agents/poll`, `/integrations/agents/{agent_id}/poll` |
| Read or publish a Bridge model list | GET, PUT | `/integrations/agents/{agent_id}/models` |
| Discover Custom Agent models | POST | `/integrations/agents/custom/models` |
| Test a webhook | POST | `/integrations/agents/webhook/test` |
| Save a report | POST | `/integrations/agents/{agent_id}/analyses` |
| Read saved reports | GET | `/agent-analyses` |
| List or issue MCP keys | GET, POST | `/mcp` |
| Change key permissions | PATCH | `/mcp/{key_id}` |
| Revoke a key | POST | `/mcp/{key_id}/revoke` |
| List users | GET | `/users` |
| Create a user | POST | `/user` |
| Change a password or role | PATCH | `/user/change-password`, `/user/{user_id}/role` |
| Delete a user | DELETE | `/user/{user_id}` |

- Filter `GET /devices` with `search` and `is_active`. Use `limit`, `offset` and `include_meta=true` for pages with counts.
- For the next page of `GET /db-metrics`, send `next_cursor` as `before` and `next_cursor_id` as `before_id`. Use `raw_only=true` for [retained original readings](docs/architecture/backend.md#metric-history).

</details>

<details>
<summary><b>Health checks and Prometheus endpoints</b></summary>

These endpoints use `http://localhost:30080` directly and require no session.

| Method | Path | Result |
| --- | --- | --- |
| GET | `/health/live` | API process status |
| GET | `/health/ready` | PostgreSQL and Redis connectivity |
| GET | `/metrics` | FastAPI and anomaly metrics for Prometheus |
| GET | `/api/prometheus/targets` | Active exporter addresses and labels for service discovery |

</details>

## Comparison with similar monitoring platforms and tools

| | MONA | Netdata | Prometheus | Grafana | Zabbix | vmanomaly | Datadog |
|---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| License | [MIT](LICENSE) | [GPLv3+](https://www.netdata.cloud/blog/important-changes-to-the-netdata-agent-dashboard/)<sup>1</sup> | [Apache-2.0](https://github.com/prometheus/prometheus/blob/main/LICENSE) | [AGPL-3.0](https://grafana.com/licensing/)<sup>2</sup> | [AGPL-3.0](https://www.zabbix.com/license) | [Enterprise](https://docs.victoriametrics.com/anomaly-detection/) | SaaS |
| Built-in ML anomaly detection | ✅ | ✅ | ❌ | 🟨<sup>2</sup> | 🟨<sup>3</sup> | ✅ | ✅ |
| Detection method | [MONA Hybrid](#how-anomaly-detection-works) with per-device gradient boosting | [k-means](https://learn.netdata.cloud/docs/netdata-ai/anomaly-detection) per metric | [PromQL rules](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/) | [DBSCAN, MAD](https://grafana.com/docs/grafana-cloud/ai-tools/machine-learning/outlier-detection/) | [STL, seasonal baselines](https://www.zabbix.com/documentation/current/en/manual/config/triggers/expression/trends) | [Online Z-score, MAD](https://docs.victoriametrics.com/anomaly-detection/components/models/) | [Basic, Agile, Robust](https://docs.datadoghq.com/monitors/types/anomaly/) |
| Data source | `node_exporter` and `windows_exporter` via Prometheus | [Netdata Agent](https://learn.netdata.cloud/docs/welcome-to-netdata/complete-product-description) | [Apps and exporters](https://prometheus.io/docs/introduction/overview/) | [Prometheus, Loki and others](https://grafana.com/docs/grafana/latest/datasources/) | [Zabbix agent, SNMP](https://www.zabbix.com/documentation/current/en/manual/config/items/itemtypes) | [VictoriaMetrics, Prometheus](https://docs.victoriametrics.com/anomaly-detection/)<sup>4</sup> | [Agent and cloud services](https://docs.datadoghq.com/metrics/overview/) |
| Official MCP server | ✅ [Built in](#mcp-server-for-ai-agents) | ✅ [Agent and Cloud](https://learn.netdata.cloud/docs/netdata-ai/mcp/) | ✅ [prometheus-mcp](https://github.com/prometheus/prometheus-mcp) | ✅ [mcp-grafana](https://grafana.com/docs/grafana/latest/ai-tools/mcp/) | ✅ [Zabbix 8.0](https://www.zabbix.com/documentation/8.0/en/manual/concepts/mcp_server) | ✅ [mcp-vmanomaly](https://docs.victoriametrics.com/ai-tools/) | ✅ [Hosted](https://docs.datadoghq.com/mcp_server/) |
| Native AI agent support | ✅ [External agents](#anomaly-integrations) | ✅ [AI SRE](https://www.netdata.cloud/features/aiml/ai-sre/)<sup>5</sup> | ❌ | ✅ [Grafana Assistant](https://grafana.com/docs/grafana-cloud/platform/grafana-assistant/configure/investigation-alerts/)<sup>5</sup> | ❌ | 🟨 [Copilot](https://docs.victoriametrics.com/anomaly-detection/ui/)<sup>6</sup> | ✅ [Bits AI](https://docs.datadoghq.com/bits_ai/bits_investigation/investigate_issues/)<sup>5</sup> |
| Metric scope | CPU, RAM | Wide | Wide | Wide | Wide | Wide | Wide |
| Setup difficulty<sup>7</sup> | [Easy](#docker-compose-without-grafana-and-alertmanager) | [Easy](https://learn.netdata.cloud/docs/netdata-agent/installation/) | [Medium](https://prometheus.io/docs/guides/node-exporter/) | [Medium](https://grafana.com/docs/grafana/latest/setup-grafana/installation/docker/) | [Hard](https://www.zabbix.com/documentation/current/en/manual/installation/install/containers) | [Medium](https://docs.victoriametrics.com/anomaly-detection/quickstart/) | [Easy](https://docs.datadoghq.com/getting_started/agent/) |
| Best for | CPU/RAM anomalies | Live host metrics | Metrics and alert rules | Dashboards | Hosts and networks | Scoring time series | Managed SaaS |

<sup>1</sup> GPLv3+ applies to the Netdata Agent.<br>
<sup>2</sup> AGPL-3.0 applies to Grafana OSS. The outlier detection methods listed here are Grafana Cloud features.<br>
<sup>3</sup> Zabbix uses statistical trigger functions such as `trendstl` and `baselinedev`.<br>
<sup>4</sup> vmanomaly also accepts metrics derived from logs and traces.<br>
<sup>5</sup> Netdata, Grafana Cloud and Datadog use their own AI agents for automatic investigations. MCP access alone does not count as native agent support.<br>
<sup>6</sup> vmanomaly Copilot is an interactive assistant for configuring models and troubleshooting in the UI.<br>
<sup>7</sup> Setup ratings are estimates for a first installation using the linked guides. MONA is **Easy** with [Docker Compose](#docker-compose-without-grafana-and-alertmanager) and **Medium** with [Terraform and kind](#terraform).

**MONA integrates directly with third-party AI agents.** When an episode opens, [MONA Bridge](#anomaly-integrations) can run Codex, Claude Code, Cursor Agent, OpenCode, GitHub Copilot or Antigravity. You can also connect your own model through an OpenAI-compatible API with [Custom Agent](docs/custom-agent.md).

**MONA fits** if you already use Prometheus and want CPU and RAM anomaly detection that learns each device's usual load. You can also train a model manually and switch between saved models.

**Netdata, Zabbix or Datadog fit** if you need broader host and service monitoring.

## How anomaly detection works

MONA Hybrid checks each device on a 30-second grid. It can start detecting pressure before a device has a trained profile. A measured zero is valid. A missing reading cannot open an episode.

| Device state | CPU | RAM |
| --- | --- | --- |
| New device or insufficient history | **MONA Shape** checks for sustained load, gradual climbs, noisy plateaus and rebounds. | **MONA Trend** combines a pretrained classifier with checks for lasting jumps, growth and high usage. |
| Trained profile | **MONA Adaptive GB** checks multiple time windows for unusual or sustained pressure. | **MONA Adaptive GB** combines a device-specific classifier with growth and pressure checks. |

**Device context** applies in both modes. MONA compares CPU runs with past jobs and their recovery. A nightly batch job that finishes on time can look different from one that overruns. When a device routinely uses at least 84% of RAM, MONA checks for critical pressure or changes from that baseline. High background usage alone does not open an episode.

**Episodes** start when CPU or RAM triggers. Further signals on the same device up to 7.5 minutes apart extend the episode. MONA records each new reason and its five-minute mean. The opening score is the highest five-minute mean among the triggering resources divided by 100. A score of `0.98` means that resource averaged 98% utilization. The score does not estimate failure probability.

<details>
<summary><b>Automatic training, manual models and recovery</b></summary>

- **Auto** trains separate gradient-boosted CPU and RAM classifiers locally after seven full days of retained history. It uses past readings and simulated incidents. If coverage is sparse, Shape and Trend stay active and the worker can retry on a later day.
- **Manual training** uses 1.5–168 recent hours (24 by default). It excludes the five minutes on either side of recorded openings and adjacent periods of high usage. Each device needs at least 179 usable readings and 60 overlapping one-hour windows with at least 90% coverage.
- **Model selection** applies the active manual model only to devices it covers. Other devices remain in Auto. MONA keeps the ten newest manual models plus the active model if older.
- **Recovery** uses a PostgreSQL checkpoint per device. Workers resume after restarts and rebuild affected histories after late readings without issuing a backlog of old episodes.

See the [decision rules](docs/architecture/anomalies.md) and [training and recovery guide](docs/architecture/ml-pipeline.md).

</details>

### MONA Hybrid benchmarks

A synthetic study tested **MONA Hybrid v1.1** on two fleets of 112 devices each. Each fleet covered 14 days and 4,704 injected incidents. Each trial had a matching control with the original workload.

| Workload | CPU recall | RAM recall | False episodes per device-week |
| --- | ---: | ---: | ---: |
| Interactive and batch jobs | 80.32% | 82.84% | 4.77 |
| Servers with high baseline RAM use | 76.93% | 60.27% | 2.29 |

Recall counts an incident only if a new episode opens for the affected resource and the control opens none during the same interval. False episodes are openings on the control workload. These results apply to the simulations in study 4.16 (holdout seed `41673`). Production results will vary.

The [public benchmark suite](benchmarks/README.md#synthetic-quality-evaluation) uses a different generator. On its eight-device validation set (seed `42`), MONA Hybrid detected **273 of 336** injected incidents. Run `uv run --no-sync python -m benchmarks.run --suite quality` after installing the development dependencies.

### Reading the dashboard

Select up to five devices for individual charts. With more devices, the dashboard shows the median and the 10th–90th percentile range. Select a peak or episode to inspect available readings within five minutes on either side. Compare the timing with scheduled jobs and application logs to investigate the cause.

The dashboard groups recent samples into one-minute intervals for ranges up to 12 hours, ten-minute intervals for longer ranges under seven days and hourly intervals from seven days onward. Changing the chart range leaves stored samples intact.

### Metric rotation and retention

**Rotation is off by default** (`METRICS_ROTATION_ENABLED=false`). When enabled, Celery Beat schedules it daily at **03:00 UTC**. The following defaults use UTC calendar days, with today counted as day 0.

| Age of readings | Stored resolution | Compose default | Terraform default |
| --- | --- | --- | --- |
| Today and the previous 30 days | Original samples, normally every 30 seconds | `METRICS_RAW_DAYS=30` | `metrics_raw_days = 30` |
| 31–90 days | 5 minutes | `METRICS_5M_DAYS=90` | `metrics_5m_days = 90` |
| 91–180 days | 30 minutes | `METRICS_30M_DAYS=180` | `metrics_30m_days = 180` |
| 181 days and older | 1 hour, retained indefinitely | `METRICS_RETENTION_DAYS=0` | `metrics_retention_days = 0` |

Each interval stores CPU and RAM statistics (avg, min, max) and the sample count. The dashboard, API and MCP combine these intervals with recent samples. MONA preserves original rows referenced by anomalies, profiles and checkpoints.

Back up PostgreSQL before enabling rotation. Set `METRICS_ROTATION_ENABLED=true` in `.env` or `metrics_rotation_enabled = true` in `terraform.tfvars` and [apply the settings](ConfigurationGuide.md#metric-history). Turning rotation off later cannot restore discarded samples.

### Anomaly alerts

On Kubernetes, cluster Prometheus scrapes `/metrics` every 15 seconds. A device qualifies if MONA recorded an episode within three minutes or confirmed one within eight minutes. `MonaAnomalyDetected` groups activity by device. Its description includes the CPU and RAM reasons and their five-minute means where available.

Nearby episodes can share an alert. Telegram shows `ALERT CLOSED` when the alert ends. Check current readings to verify recovery. The dashboard retains the individual episodes. See [Alertmanager configuration](ConfigurationGuide.md#telegram-alerts) and [metric definitions](docs/architecture/infrastructure.md#anomaly-alerts).

### Upgrading to MONA v2

Stop the old workers and scheduler, back up PostgreSQL and run `alembic upgrade head` with the v2 code before starting the new services. The migration archives v1 manual models and leaves recorded metrics and anomalies in place. Train a new manual model if needed. The historical v1 scores have a different meaning. Remove the obsolete v1 detector settings listed in the [configuration guide](ConfigurationGuide.md).

Review MCP keys after upgrading. Existing keys become read-only. Administrators can restore write access individually on the MCP page.

## Anomaly integrations
![MONA AI integrations](https://github.com/gwill1337/Images/raw/main/MONA/MONA_AI_Integrations.gif)

Open [Integrations](http://localhost:30081/integrations) as an administrator. Each new episode can trigger the integrations you enable. Later signals update that episode without triggering another delivery.

| Integration | What happens when an episode opens |
| --- | --- |
| **MONA Bridge** | Bridge receives the episode over a long poll and runs a local CLI agent such as Codex, Antigravity, Claude Code, OpenCode, GitHub Copilot or Cursor Agent. |
| **[Custom Agent](docs/custom-agent.md)** | The ML worker sends the episode and prompt to an OpenAI-compatible API and saves the response in **Agent Reports**. |
| **[Webhook](ConfigurationGuide.md#anomaly-integrations)** | The ML worker sends a JSON POST containing `prompt` and `anomaly`. Use **Send test** to check the destination and set a cooldown per device. |

To start Bridge, sign in to the chosen CLI and run the following command from the repository root on the same host as MONA. For a remote deployment, use the HTTPS address shown in the setup panel.

```bash
uv run -m bridge http://localhost:30081
```

Sign in to MONA, select the agent and leave Bridge running. CLI agents can also save analyses in [Agent Reports](http://localhost:30081/integrations/reports). Signed-in users and MCP clients with read access can see saved reports. Review prompts and local file permissions before sharing log excerpts.

## MCP server for AI agents

Both deployments start a [FastMCP](https://github.com/jlowin/fastmcp) server at `http://localhost:30082/sse`.

1. Create a key on the [MCP page](http://localhost:30081/mcp) or with `POST /api/v1/mcp`. Copy it when issued.
2. Connect your client over SSE and send `Authorization: Bearer <YOUR_API_KEY>`. Keep the default read-only access for investigations.
3. Ask the client to find the latest episode with `get_mona_anomalies`, inspect `get_anomaly_context` and compare earlier episodes with `get_similar_anomalies`.

Enable **Allow write access** only for clients that should add or remove devices, train models or switch the active model without interactive confirmation. You can [change access or revoke a key](docs/architecture/mcp.md#managing-mcp-keys) at any time.

<details>
<summary><b>Client configuration examples</b></summary>

For Claude Code, run the following command with your key.

```bash
claude mcp add --transport sse mona http://localhost:30082/sse \
  --header "Authorization: Bearer <YOUR_API_KEY>"
```

For clients that accept an `mcpServers` configuration, use the same URL and header.

```json
{
  "mcpServers": {
    "mona": {
      "url": "http://localhost:30082/sse",
      "headers": { "Authorization": "Bearer <YOUR_API_KEY>" }
    }
  }
}
```

</details>

<details>
<summary><b>All 16 MCP tools, prompts and resources</b></summary>

| Tool | Access | Purpose |
| --- | --- | --- |
| `get_mona_health` | Read | Check API, PostgreSQL, Redis and Prometheus health |
| `get_prometheus_targets` | Read | List exporter targets from the MONA API |
| `get_mona_devices` | Read | List monitored devices |
| `get_device_metrics` | Read | Page through readings or summarize a time range with `mode="summary"` |
| `get_mona_anomalies` | Read | Filter episodes by ID, time, device and score |
| `get_anomaly_context` | Read | Inspect the opening reading, surrounding metrics and nearby episodes |
| `get_similar_anomalies` | Read | Rank earlier episodes on the same device by CPU and RAM differences |
| `get_agent_reports` | Read | Retrieve saved analyses for an episode |
| `get_task_status` | Read | Check a background task |
| `get_model_info` | Read | Inspect the active model and stored model count |
| `list_models` | Read | List manually trained models |
| `add_mona_device` | Write | Register a device |
| `remove_mona_device` | Write | Remove a device by IP address |
| `train_anomaly_model` | Write | Start a background training task |
| `activate_model` | Write | Select a saved model |
| `deactivate_model` | Write | Return to Auto |

Use the `diagnose_mona` and `investigate_anomaly` prompts for guided checks. The server also exposes `mona://docs/overview` and `mona://docs/metrics`. See the [MCP guide](docs/architecture/mcp.md) for authentication, investigation windows and report pagination.

</details>

![MONA MCP page for creating API keys](https://github.com/gwill1337/Images/raw/main/MONA/MONA_mcp.gif)

## Architecture

Device Prometheus discovers active exporters through `/api/prometheus/targets` and scrapes their metrics. MONA stores paired CPU and RAM readings in PostgreSQL, where workers also save episodes and detection checkpoints. When a new episode commits, PostgreSQL notifies FastAPI. The API wakes listening Bridge clients and queues any enabled Custom Agent and Webhook jobs.

```mermaid
---
config:
  flowchart:
    nodeSpacing: 26
    rankSpacing: 42
    padding: 10
---
flowchart TB
    E["Exporter"] --> P["Device Prometheus"]
    P --> C["Celery · collect"]
    Beat["Celery Beat"] -.-> C
    Beat -.-> D["Celery · ml<br/>MONA Hybrid"]
    C -->|CPU and RAM| DB[(PostgreSQL)]
    D <-->|Readings and episodes| DB
    DB -->|Data and notifications| API["FastAPI"]
    DB --> MCP["MCP server"]
    MCP --> Clients["AI agents"]
    API --> UI["Dashboard and<br/>Agent Reports"]
    API -->|Long poll| B["MONA Bridge"]
    B --> CLI["Local CLI agents"]
    API --> Jobs["Celery · ml<br/>Integration jobs"]
    Jobs --> CA["Custom Agent<br/>OpenAI-compatible API"]
    Jobs -->|JSON POST| WH["Webhook"]
    API -->|/metrics| CP["Cluster Prometheus<br/>Kubernetes only"]
    CP --> AM["Alertmanager"]
```

### Celery queues and ML worker autoscaling

Celery Beat schedules collection and detection independently every 30 seconds. Redis brokers both queues and stores task results, sessions and rate limits.

| Queue | Work | Default processes per worker |
| --- | --- | --- |
| `collect` | Query Prometheus and store readings | 1 dedicated process |
| `ml` | Detection, training, optional rotation, Custom Agent analysis and webhook delivery | 1–8 processes, scaled automatically |

Collection has its own worker, so new samples do not wait behind training or history replays. [Docker Compose](docker-compose.prod.yml) sets `--autoscale=8,1`. In [Helm](mona-chart/values.yaml), `celeryWorker.ml.minProcesses` and `celeryWorker.ml.maxProcesses` control the pool inside each worker pod. The pod count stays independent.

### PostgreSQL

PostgreSQL stores readings (`metrics`), archived intervals (`metrics_aggregated`), episodes (`anomalies`), automatic profiles (`device_profiles`), manual models (`trained_models`) and per-device checkpoints (`detection_states`). See the [database models](mona_core/db/tables/).

The `metrics` table has a B-tree index on `(device, timestamp)` and a [BRIN index](https://www.postgresql.org/docs/current/brin.html) on `timestamp`.

<details>
<summary><b>Inspect the built-in PostgreSQL database on Kubernetes</b></summary>

Use the MONA cluster context and substitute your configured database user and database name if you changed the defaults.

```bash
kubectl -n mona exec -it statefulset/postgres-statefulset -- psql -U myuser -d mydb
```

In `psql`, run `\d metrics` to see both indexes.

</details>

See the [architecture guide](ARCHITECTURE.md) for module boundaries and the [infrastructure guide](docs/architecture/infrastructure.md) for deployment, target discovery and alert delivery.

## Authentication

- **Web and REST** use a Redis session. `POST /api/v1/auth/login` sets an `HttpOnly`, `SameSite=Lax` cookie named `user_session`. Sessions last 12 hours by default. Local and internal modes set `Secure` by default. Logout clears the cookie and session.
- **Users** can view measurements, episodes and reports. **Administrators** manage devices, accounts, integrations, MCP keys and training. The API returns `401` for a missing or expired session and `403` for insufficient permissions.
- **MCP clients** use individual bearer keys. New keys are read-only by default.
- **Probes and Prometheus** use the unauthenticated health, metrics and target discovery endpoints on the API port. Keep that port restricted to trusted clients.

## CI

[GitHub Actions](.github/workflows/ci.yml) checks pushes and pull requests targeting `main` or `dev`. It runs Gitleaks, Checkov, Terraform checks, Helm lint, yamllint, Ruff, mypy and pytest, then builds the Docker images and scans them with Trivy. See [local verification commands](docs/workflow.md#verify-changes).

## FAQ

**What does MONA monitor?** CPU and RAM utilization. Use the [exporter ports](#quick-start) for each device, including any custom port you configured.

**Do I need Kubernetes?** No. Docker Compose includes MONA Hybrid, the Dashboard, integrations and MCP. The bundled Grafana and Alertmanager stack requires Kubernetes.

**Why is a device missing readings?** Check [target discovery](http://localhost:30080/api/prometheus/targets) and the Prometheus scrape status. The target must be active, report `up=1` and expose both CPU and RAM. With an external Prometheus, keep the `physical_pc="true"` label from the [scrape configuration](prometheus/prometheus.yml).

**What does Windows Exporter need to expose?** The [collector](mona_core/tasks.py) uses `windows_cpu_time_total`, `windows_cs_physical_memory_bytes` and either `windows_os_physical_memory_free_bytes` or `windows_memory_available_bytes`. Check the metric names in Prometheus if a Windows target is up but the chart is empty.

**Can AI agents use MONA?** Yes. Use [MCP](#mcp-server-for-ai-agents) to investigate on demand, or [Bridge and Custom Agent](#anomaly-integrations) to run an analysis when an episode opens.

## License

[MIT](LICENSE). See [CONTRIBUTING.md](CONTRIBUTING.md) and the [changelog](CHANGELOG.md).
