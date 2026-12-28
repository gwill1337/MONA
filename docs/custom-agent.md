# Custom Agent

Run your OpenAI-compatible server on the host machine as usual. It does not
need to join a Docker network or run in Kubernetes. The settings below apply
only to MONA. Use a host address that MONA can reach. For example, a server
at `http://localhost:11434/v1` on the host can typically be reached from
Docker Desktop at `http://host.docker.internal:11434/v1`.

MONA sends a new anomaly to the server from the ML worker.
The API loads model IDs. Both services must be able to reach the same server.
Bridge is not involved. Only connect trusted servers since they receive the
prompt, device name, timestamps, reason, score and measurements.

## MONA running in Docker

By default, administrators can enter public URLs and the Docker Desktop
gateway `host.docker.internal` in the UI. For other private networks or to
restrict destinations, set a JSON array of exact trusted roots in
`dev/.env.dev` (development) or `.env` (production). When set, only listed
roots are allowed. An explicit `[]` blocks all requests. Omit the variable
entirely to use the default policy.

```dotenv
CUSTOM_AGENT_URLS='["http://host.docker.internal:11434/v1","http://192.168.1.20:1234/v1"]'
```

Requests check DNS answers and connect to a validated address without
following redirects. Loopback, link-local and multicast addresses are
blocked even for listed URLs. Use network egress rules to isolate internal
services from MONA.

If the server requires a bearer token, generate a Fernet key once with
`uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.
Set `CUSTOM_AGENT_ENCRYPTION_KEY` to this value on the API and ML worker.
Keep it private and stable. Changing it requires re-entering saved API keys.
Use HTTPS for credentials across a network.

Recreate the development services after changing the environment.

```sh
docker compose -p mona-dev --env-file dev/.env.dev -f dev/docker-compose.dev.yml up -d --no-deps api celery-ml
```

## MONA running in Kind with Helm

Use a host address reachable from both pods. Inside a pod, localhost refers
to the pod. For a private host set the following in
`terraform/terraform.tfvars` and apply the Terraform changes.

```hcl
custom_agent_urls = ["http://192.168.1.20:11434/v1"]
```

For bearer tokens, create a Secret named `mona-agent-credentials` in the
release namespace with the key `CUSTOM_AGENT_ENCRYPTION_KEY` before starting
the pods. Restart API and ML worker pods after changing this Secret.

## Event delivery

After a committed INSERT into `anomalies`, PostgreSQL sends the new ID on
`mona_anomaly`. The API wakes CLI long polls and independently queues Custom
Agent analyses on Celery. This also works for direct SQL inserts without
Bridge. Redis reserves each agent and anomaly pair for one hour across API
replicas, separately from device cooldown. The listener reconnects after a
disconnect. Notifications missed during downtime, queue overflow or broker
failures are not replayed. Restart both API and worker when upgrading from
detector-based dispatch.

## Integrations → Custom Agent

1. Enter the Base URL and optional API Key. Use the API root, without
   `/models` or `/chat/completions`. A bare origin defaults to `/v1`.
2. Click **Load models** or type a Model / Agent ID manually. Servers without
   model discovery can still support chat completions.
3. Set the prompt and cooldown, enable the agent and save. The cooldown starts
   at each attempt and skips further episodes for the same agent and device.
   Set it to zero to process every new episode.
4. Open **Agent Reports** after the next new episode. MONA saves the first
   text response as Markdown. Updates to an existing episode do not trigger a
   new request. Failed requests are logged by the worker without automatic
   retries. The anomaly remains available on the dashboard.

To change servers, remove or replace the saved API key. MONA never forwards
a previously saved key to a different Base URL.
