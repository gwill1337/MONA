# MONA v2 configuration guide

This guide covers the main options and flags for configuring MONA. There are two ways to run it: with Terraform (`terraform.tfvars`) or with Docker Compose (`.env`).

The first part shows the **minimal setup**, which is enough to start MONA. The second part describes **all options** in detail.

---

# Minimal setup

Only the required options are listed here. Everything else uses default values.

## Terraform

### 1. Create `terraform.tfvars`

From the root folder of the project, go to the `terraform` folder and copy the example file.

For bash (Linux):
```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars
```

For PowerShell (Windows):
```powershell
cd terraform
Copy-Item terraform.tfvars.example terraform.tfvars
```

### 2. Fill in `terraform.tfvars`

```hcl
# Usernames and passwords (lists go in pairs by position)
admin_username = ["admin"]
admin_password = ["change_me"]
user_username  = ["user1"]
user_password  = ["change_me"]

# Physical PCs to monitor, format: jobName:host[:port] (port defaults to 9100)
exporters = "pc-home:10.0.0.10,pc-test:10.0.0.8:9543"

# Postgres (the password is generated automatically)
postgres_user = "myuser"
postgres_db   = "mydb"
postgres_port = 5432

# Grafana
grafana_admin_password = "change_me"
```

For Telegram delivery, configure both [receiver settings](#telegram-alerts). The dashboard shows recorded anomalies independently of message delivery.

### 3. Start

**Windows:**
```Powershell
.\deploy.ps1 -all # or .\deploy.ps1 -deploy
```

**Linux/MacOS:**
```makefile
make all
```
## Docker Compose

### 1. Create `.env`

Copy the example file to `.env` before running `docker-compose`.

For bash (Linux):
```bash
cp env.example .env
```

For PowerShell (Windows):
```powershell
Copy-Item env.example .env
```

### 2. Fill in `.env`

```env
# Postgres
POSTGRES_USER=myuser
POSTGRES_PASSWORD=change_me
POSTGRES_DB=mydb
POSTGRES_PORT=5432

# Usernames and passwords (lists go in pairs by position)
ADMIN_USERNAMES=admin
ADMIN_PASSWORDS=change_me
USER_USERNAMES=user1
USER_PASSWORDS=change_me

# Physical PCs to monitor, format: jobName:host[:port] (port defaults to 9100)
EXPORTERS=pc-home:10.0.0.10,pc-test:10.0.0.8:9543
```

### 3. Start

```bash
docker compose -p mona-prod --env-file .env -f docker-compose.prod.yml up -d --build
```

## Web access

Caddy serves the React app and forwards `/api/v1/*` to FastAPI on the container network. Use the same address for the UI and API. No public domain, DNS provider or router port forwarding is required.

| Compose mode | Settings in `.env` | Address to open |
| --- | --- | --- |
| Host only (default) | `APP_MODE=local`, leave `APP_BIND` unset | `http://localhost:30081` |
| LAN test | `APP_MODE=lan`, `APP_BIND=192.168.1.100` | `http://192.168.1.100:30081` |
| LAN HTTPS | `APP_MODE=internal`, `APP_BIND=192.168.1.100` | `https://192.168.1.100` after installing the root |

Replace the example IP with the IPv4 address of the **host running MONA**. Reserve it in DHCP if possible. Allow the web ports only from the intended subnet in the host firewall. In either LAN mode use the selected IP on the host too. Other published services stay on loopback.

**HTTP risk.** A network observer can read passwords, session cookies and API responses sent over LAN HTTP. Use HTTPS for normal access. Sign out before changing modes and clear old site cookies if moving between HTTP and HTTPS on the same IP.

After the initial build, switch modes by editing `.env` and running the following from the repository root. Compose recreates the affected containers. A simple restart does not reload the environment.

```sh
docker compose -p mona-prod --env-file .env -f docker-compose.prod.yml up -d --no-build
```

To return to host-only access, set `APP_MODE=local`, remove `APP_BIND` and `APP_HOST` and run the same command. Use the same Compose project name throughout.

### Trust the local HTTPS certificate

1. Start in `internal` mode. Wait for the web container to become healthy. Export only the public root on the MONA host.

   ```sh
   docker compose -p mona-prod --env-file .env -f docker-compose.prod.yml cp react:/data/caddy/pki/authorities/local/root.crt ./mona-root.crt
   openssl x509 -in mona-root.crt -noout -fingerprint -sha256
   ```

2. Transfer the file through a trusted channel. Compare the certificate's SHA-256 fingerprint on the client with the value on the host before trusting it. For Windows without OpenSSL, compare file hashes on both devices using `Get-FileHash .\mona-root.crt -Algorithm SHA256`. A file hash and an X.509 fingerprint use different inputs. Compare like with like.
3. Install the certificate only on devices you control. On Windows use the current user's **Trusted Root Certification Authorities** store. On macOS import it in Keychain Access and enable SSL trust. On Android choose **Install a CA certificate** under security settings. On iOS or iPadOS install the profile, then [enable full trust](https://support.apple.com/en-us/102390). Browser and CLI trust stores can differ. To revoke trust remove this specific root or profile from each store.
4. Open the HTTPS address from the table. Caddy renews the site certificate. Its private CA keys stay in the project's `caddy-data` volume. Protect it like a secret. A new project or deletion of this volume creates a different CA and requires repeating the trust steps. Avoid `down -v`, which also deletes application data.

### Options and troubleshooting

- `APP_PORT` defaults to 30081. In `internal` this port redirects browser navigation to HTTPS and refuses API calls. `HTTPS_PORT` defaults to 443. If occupied, use a different free port such as 9443 and include it in the URL. Only `internal` publishes it.
- For a local DNS name set `APP_HOST=mona.home.arpa` in `internal`, make it resolve to `APP_BIND` on each client and open that name. If the address changes, update the bind and DNS, recreate the containers and verify the certificate matches the URL. Check DNS, trust and the selected port before retrying. Never bypass a certificate warning.
- Leave `SECURE_COOKIES` unset for automatic selection. The session cookie stays Secure on `localhost` and HTTPS. Only LAN HTTP relaxes it. Forcing `true` prevents a browser from keeping the session on a LAN HTTP address. Explicit `false` disables Secure and is rejected in `internal`. On the host, prefer the literal name `localhost` for HTTP login.
- If Docker reports a network overlap, set `WEB_SUBNET_PREFIX` to three unused private IPv4 octets for the dedicated /29 proxy network. Its default is `172.29.247`. The API trusts forwarded headers from the Caddy address only.
- The Docker build excludes local frontend environment files. To target a separate API deliberately, pass `VITE_API_URL` and optionally `VITE_API_VER` as Docker build arguments. Keep all secrets out of frontend variables. For local Vite development unset any stale API override. Vite proxies to `127.0.0.1:30080` on the host and `api:8000` in dev Compose.
- For Bridge on the host keep using `http://localhost:30080`. Remote Bridge requires HTTPS and trust in the Caddy root in its HTTP client. Local MCP clients use `http://localhost:30082/sse` with their own API keys. Sharing the web UI does not publish MCP, Swagger, Prometheus or target discovery.

---

# Full configuration

MONA Hybrid runs automatically. CPU and RAM context checks apply in Auto and Manual modes without additional environment variables. Select the manual training period in the UI or API. See [detection and training](README.md#how-anomaly-detection-works).

For an upgrade, stop the previous workers and scheduler, back up PostgreSQL and run `alembic upgrade head` with the new code before starting workers. The migrations archive v1 manual models, add per-device detection state and index the anomaly timestamps. Remove the obsolete detector settings `window`, `min_points`, `contamination` and `score_threshold` from older `terraform.tfvars` files. Terraform no longer declares these variables.

## Metric history

Fresh PostgreSQL databases use a BRIN index on `metrics.timestamp` and the
existing B-tree on `(device, timestamp)`. Both work with rotation disabled.

| Compose variable | Terraform variable | Helm key under `metricsRotation` | Default |
| --- | --- | --- | --- |
| `METRICS_ROTATION_ENABLED` | `metrics_rotation_enabled` | `enabled` | `false` |
| `METRICS_RAW_DAYS` | `metrics_raw_days` | `rawDays` | 30 |
| `METRICS_5M_DAYS` | `metrics_5m_days` | `fiveMinuteDays` | 90 |
| `METRICS_30M_DAYS` | `metrics_30m_days` | `thirtyMinuteDays` | 180 |
| `METRICS_RETENTION_DAYS` | `metrics_retention_days` | `retentionDays` | 0 |

To enable rotation, set `METRICS_ROTATION_ENABLED=true` in `.env`
(`dev/.env.dev` for development) or `metrics_rotation_enabled = true` in
`terraform.tfvars`. Recreate the API, workers and Beat with the same settings.
Set the flag to `false` and recreate them to stop future rotations and expiry.
The dashboard and API continue to read stored intervals.

**Back up data before enabling rotation.** At 03:00 UTC Celery Beat sends
`tasks.rotate_metrics` to the existing ML queue. The first run processes
the backlog one UTC day per transaction. Later runs handle newly eligible
days, missed runs and late samples. The worker needs a direct PostgreSQL
connection or session pooling for its advisory lock.

The defaults keep today and the previous 30 complete UTC days at original
resolution. Older samples keep 5-minute intervals through day 90, 30-minute
intervals through day 180 and hourly intervals thereafter. Set the three
age thresholds in increasing order, starting at 7 days or more for training.
Zero keeps hourly history indefinitely. A positive retention limit must
exceed the last threshold. For example, 365 expires days older than one year.

Each interval stores CPU and RAM means, minima, maxima and a sample count.
Increasing the windows or disabling rotation cannot recover discarded samples,
the exact time of a peak or the original sequence for a full detector replay.
MONA preserves original rows linked to anomalies, profiles and checkpoints
even after expiry. It defers pending detector history until a valid checkpoint
covers it. Check the worker logs for processed days, input counts and runtime.
PostgreSQL can reuse freed space after vacuuming, so the database file may
not immediately shrink.

## Anomaly integrations

Open **Integrations** to configure an agent or webhook. Only administrators
can change these settings. Each new episode triggers delivery. Further
signals in the same episode update the dashboard without triggering another
delivery.

| Integration | Where it runs | Setup |
| --- | --- | --- |
| CLI agent | MONA Bridge on a machine with the chosen CLI | Sign in to the CLI, copy the Bridge command from the setup panel and run it from the repository root. Remote connections require HTTPS. |
| [Custom Agent](docs/custom-agent.md) | API for model discovery and ML worker for analysis | Enter an OpenAI-compatible API root and choose a model. |
| Webhook | API for tests and ML worker for delivery | Enter the full endpoint URL. Use **Send test** to send a sample event before enabling delivery. |

Custom Agent and Webhook have separate destination lists. In Compose use
JSON arrays in `.env`. In Terraform use lists in `terraform.tfvars`.

| Destination | Compose | Terraform | Helm |
| --- | --- | --- | --- |
| Custom Agent API roots | `CUSTOM_AGENT_URLS` | `custom_agent_urls` | `customAgent.urls` |
| Full webhook URLs | `WEBHOOK_URLS` | `webhook_urls` | `customAgent.webhookUrls` |

Omit a list to allow public addresses and `host.docker.internal`. Set it
to `[]` to block that integration. To allow a private LAN destination, list
its exact URL. Both the API and ML worker need access. For saved bearer
tokens, configure the same [encryption key](docs/custom-agent.md#mona-running-in-docker)
on both services. See the [Kubernetes Secret instructions](docs/custom-agent.md#mona-running-in-kind-with-helm)
for Helm deployments.

A webhook receives a JSON POST with `prompt` and `anomaly`. Each request has
a five-second timeout. Any 2xx response indicates success. **Send test**
makes one request with device `MONA-test` and ID `0`.

For automatic delivery, the worker retries temporary DNS failures, refused
connections, connection timeouts and HTTP 429. It waits 5, 10 and 20 seconds
before successive retries. A longer `Retry-After` on a 429 takes precedence.
The worker stops if another five-second request would exceed 60 seconds
from the first attempt, the webhook is disabled or its URL changes.
Other failures stop delivery. After a read timeout, a dropped connection
or a 5xx response, the receiver may already have acted on the POST.

Only the first automatic attempt starts the cooldown for that integration
and device. Retries leave it unchanged. Set cooldown to zero to allow every
new episode.

Saved agent reports are visible to signed-in users and read-enabled MCP
keys. Review what a CLI can include from local files before enabling report
storage. See [MCP access controls](docs/architecture/mcp.md#managing-mcp-keys).

## Configuration `terraform.tfvars`

### Web access with kind

Use Terraform 1.2 or later. The default is `local` on `127.0.0.1:30081`. For a temporary LAN HTTP test set `app_mode = "lan"` with the host LAN IPv4. For local HTTPS, edit these settings in `terraform/terraform.tfvars`.

```hcl
app_mode       = "internal"
app_bind       = "192.168.1.100"
app_host       = "" # or a local DNS name that resolves to app_bind
app_port       = 30081
https_port     = 443
secure_cookies = null
```

**Before applying**, replace the example IP and back up the database. Review `terraform -chdir=terraform plan` from the repository root. Changing port mappings or mounts can replace the cluster, including the built-in PostgreSQL data in `emptyDir`. The automatic deployment commands skip the approval prompt.

kind maps the selected HTTPS port to NodePort 30443. Other services stay on loopback. Docker must have access to the host directory `~/.mona/kind/caddy` under the account running Terraform. It holds private CA keys. Restrict access and protect backups. Reusing this directory preserves trust across Pod and cluster replacements. Deleting it or switching accounts can require trusting a new CA. The Compose and kind installations have separate roots.

After deployment, use the kubeconfig for the MONA cluster. From the host, export the public root only.

```sh
kubectl -n mona exec deployment/mona-react -- cat /data/caddy/pki/authorities/local/root.crt > mona-root.crt
```

In Windows PowerShell use `kubectl -n mona exec deployment/mona-react -- cat /data/caddy/pki/authorities/local/root.crt | Set-Content -Encoding ascii mona-root.crt`. Follow the [fingerprint and trust steps](#trust-the-local-https-certificate) and open `https://192.168.1.100` or the configured DNS name. Include the port if it differs from 443.

### Limiter settings

The limiter uses Redis to count failed login attempts.

```hcl
max_attempts    = 5      # max failed login attempts
lockout_seconds = 300    # how long the user is blocked after too many attempts (300 s = 5 min)
session_ttl     = 43200  # how long a login session lives (43200 s = 12 hours)
```

### Telegram alerts

```hcl
telegram_bot_token = ""  # token of your bot, you can get it from @BotFather
telegram_chat_id   = ""  # ID of the chat where the bot sends alerts
```

Terraform passes both values to the Alertmanager receiver. Without valid credentials, Telegram cannot deliver messages. The Kubernetes monitoring stack evaluates the rules separately from device metric collection.

The default `MonaAnomalyDetected` alert includes the device, reasons and five-minute means. To configure another receiver, use the shared `summary` and `description` annotations. No dashboard link is required. Update any custom routes that match the former `MonaMLAnomalyDetected` name.

If the dashboard shows an episode but no alert arrives, check the cluster Prometheus target for FastAPI and query `mona_anomaly_collection_success`. A value of 1 means the database query succeeded. Check `mona_anomaly_active` for recent activity and `mona_anomaly_reason_mean_percent` for its causes. See [alert timing and troubleshooting](docs/architecture/infrastructure.md#anomaly-alerts).

### Usernames and passwords

```hcl
admin_username = ["admin", "admin2"]
admin_password = ["admin123", "test_123"]
user_username  = ["user1"]
user_password  = ["userpass1"]
```

Admins and users are separate lists. The username and password lists go in pairs by position: the first username gets the first password, and so on. Both lists must have the same length.

### Exporters

Comma-separated `jobName:host[:port]` entries for physical PCs. The port is optional and defaults to `9100`.

```hcl
exporters = "pc-home:10.0.0.10,pc-test:10.0.0.8:9543,pc-test2:10.0.1.1"
```

### Postgres

The Postgres password is generated automatically during `terraform apply`, so you don't set it here.

```hcl
postgres_user = "myuser"
postgres_db   = "mydb"
postgres_port = 5432
```

### Grafana

```hcl
grafana_admin_password = "admin123"
```

### Log level

Possible values: `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`. The default is `INFO`.

```hcl
LOG_LEVEL_FASTAPI       = ""
LOG_LEVEL_CELERY_BEAT   = ""
LOG_LEVEL_CELERY_WORKER = ""
```

### Postgres, Redis and Prometheus (built-in or external)

By default, MONA starts its own Postgres, Redis and device-metrics Prometheus. If you want to use an external service, set the matching flag to `false` and fill in the URL. For external Postgres (Supabase, etc.) you need an IPv4 address.

```hcl
postgres_enabled      = true
external_postgres_url = ""
migration_enabled     = true
redis_enabled         = true
external_redis_url    = ""
prometheus_enabled      = true
external_prometheus_url = ""
```

- `postgres_enabled`, `redis_enabled` and `prometheus_enabled`: `true` starts the built-in service, `false` uses the external URL.
- `external_postgres_url`, `external_redis_url` and `external_prometheus_url`: connection strings for your own services. Used only when the flag above is `false`.
- `migration_enabled`: if `false`, Alembic migrations are not run when the infrastructure starts. This option works only in Terraform.

## Configuration `.env` for Docker Compose

The limiter settings follow the same conventions as in `terraform.tfvars`. Docker Compose runs MONA Hybrid and exposes `/metrics`. It does not bundle cluster Prometheus or Alertmanager.

### Log level

Possible values: `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`. The default is `INFO`.

```env
LOG_LEVEL=INFO
```

### Postgres

Unlike Terraform, here you set the password yourself. Do not leave `changeme`.

```env
POSTGRES_USER=myuser
POSTGRES_PASSWORD=changeme
POSTGRES_DB=mydb
POSTGRES_PORT=5432
```

### Limiter settings

```env
max_attempts=5
lockout_seconds=300
session_ttl=43200
```

### External Postgres, Redis and Prometheus

By default, MONA uses the built-in Postgres, Redis and Prometheus. To use external services, uncomment these lines and fill in the URLs. For external Postgres (Supabase, etc.) you need an IPv4 address.

```env
#database_url=
#redis_url=
#prometheus_url=http://prometheus.example.org:9090
```

With an external Prometheus, add `--scale prometheus=0` to the production Compose `up` command to skip the bundled container.

For either deployment, use a Prometheus base URL reachable from MONA. Copy the `dynamic-exporters` job from `prometheus/prometheus.yml` into the external Prometheus configuration. Keep the `physical_pc="true"` label for MONA's CPU and RAM queries.

**Upgrading an external scraper.** Direct API port 30080 now binds to loopback. A Prometheus process on the host can use `http://127.0.0.1:30080/api/prometheus/targets`. A scraper on the Compose backend network can use `http://api:8000/api/prometheus/targets`. For another machine use a private tunnel or a separate restricted proxy that allows only this discovery path from the scraper. It returns device addresses without authentication. Verify that Prometheus can still reach the exporters.

### Usernames and passwords

Separate several values with commas, for example `admin,admin2`. As in Terraform, the lists go in pairs by position.

```env
ADMIN_USERNAMES=admin
ADMIN_PASSWORDS=admin123
USER_USERNAMES=
USER_PASSWORDS=
```

### CORS

Allowed browser origins for a separately hosted API. The built-in same-origin proxy requires no CORS changes when switching modes.

```env
CORS_ORIGINS=["http://localhost:30081"]
```

### Exporters

Comma-separated `jobName:host[:port]` entries for physical PCs; the port defaults to `9100`.

```env
EXPORTERS=pc-office:10.0.0.8,pc-lab:10.0.0.9:9543
```

---

# Security notes

- Change all default passwords (admins, users, Grafana, Postgres) before you deploy.
- Do not commit `terraform.tfvars` or `.env` to git. They contain secrets.
