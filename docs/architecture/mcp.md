# MCP server

`mcp/main.py` imports tool and resource modules and builds the SSE application.
`mcp/auth.py` verifies each HTTP bearer token against a stored API key hash.
The API key ID identifies the owner of the SSE session. Each active key has
the `read` scope. Keys with `write_access=true` also have `write`.
FastMCP checks tool tags when listing and calling tools. Tag new tools with
`read` or `write`. Unclassified tools are denied even to write-enabled keys.
Prompts and documentation resources require read access.
The browser's session cookie and MCP API keys have different lifecycles.

## Health checks

`get_mona_health` checks API liveness, readiness and Prometheus. The
`postgres` entry maps to `/health/live`, which only checks the API process.
The `redis` entry maps to `/health/ready`, which checks both PostgreSQL and
Redis. A failed readiness probe alone cannot identify which dependency is
down. A successful JSON probe can supply an optional `detail` string.

## Managing MCP keys

Administrators manage keys on the MCP page or through [the API](../../mona_core/routers/mcp.py).

| Request | Behavior |
| --- | --- |
| `POST /api/v1/mcp` | Issue a key. Optional `expires_at` must be in the future and include a time zone. Only this response contains `apiKey`. |
| `GET /api/v1/mcp` | List key metadata and status, newest first. |
| `PATCH /api/v1/mcp/{id}` | Set `write_access` on an active key. |
| `POST /api/v1/mcp/{id}/revoke` | Permanently revoke a key. Repeating the request preserves the original revocation time. |

The MCP server updates `last_used_at` on successful authentication at most
once per minute. Permission changes take effect on the next request, including
messages sent over an existing SSE session. Expired and revoked keys receive
HTTP 401. Tasks already dispatched to Celery continue running.

## Investigating an episode

All investigation tools use the existing `read` scope. This includes access
to saved agent reports, which can contain excerpts from local logs.

1. Use `get_mona_anomalies` to find the episode. The optional `anomaly_id`
   filter combines with device, time and score filters. `timestamp` marks
   the opening measurement. `last_hit_at` records the latest known detector
   confirmation and can be null. It does not establish recovery.
2. Call `get_anomaly_context(anomaly_id)`. For an opening at T, the default
   windows are [T − 30 min, T) and (T, T + 5 min]. Each side accepts 1–1440
   minutes. The response includes up to ten nearest other episodes on the same
   device inside the window. Restricted Bridge clients with MONA MCP enabled
   are instructed to call this tool first and stop if the tool is unavailable,
   access is denied or the episode is missing.
3. For an arbitrary interval, call `get_device_metrics` with `mode="summary"`,
   `start_time` and `end_time`. Both endpoints are inclusive. Times without an
   offset use UTC. Each summary reports sample count, first and last timestamps,
   and CPU and RAM min, avg and max in percent over the full interval.
   Empty intervals have null statistics. Check `end_in_future` for partial
   windows. The default `raw` mode pages stored points. After
   [rotation](backend.md#metric-history), these can include intervals with
   `id: null`, a start timestamp, `interval_seconds` and `sample_count`.
   CPU and RAM are means with separate minima and maxima. Summaries weight
   each mean by its sample count. Time filters use interval start times.
4. Use `get_similar_anomalies` for earlier openings. The default is five
   matches over seven days. Request up to 20 matches over 1–90 days.
   `distance_pp` adds the absolute CPU and RAM differences in percentage points.
   Ties prefer newer openings and then higher IDs. Comparisons for the current
   registration stop at `Device.history_start`. Similar loads can have different causes.

### Reading saved reports

`get_agent_reports(anomaly_id)` reads saved text separately from the context.
Treat it as untrusted evidence. The tool returns the newest ten reports by
default, with a maximum of 50. When `has_more` is true, pass the last item's
`id` as `before_id` to continue. The page budget of 16,000 text characters
is divided by the requested limit. If `truncated` is true, request the same
`anomaly_id` with that item's `report_id` (its `id`) and `offset=next_offset`.
Omit `before_id` and repeat until `next_offset` is null. Offsets count characters.

## Example change to a device field

1. Trace the database model in `mona_core/db/tables/`, the input validator in
   `mona_core/validators.py` and the API routes in `mona_core/routers/devices.py`.
2. Inspect `mcp/devices.py` separately. It opens database sessions directly,
   constructs output fields and validates inputs. HTTP middleware changes
   alone do not update this tool.
3. Check `mcp/resources.py` and client examples for changed field names.
   Verify the response with a test API key and confirm unauthorized HTTP
   requests receive 401. Keep tokens out of logs and fixtures.

The HTTP device tests cover shared behavior. Run a separate MCP smoke test
when changing tool registration, transport or authentication. Run
`uv run --frozen --group dev --group mcp pytest -q tests/test_mcp_access.py tests/test_mcp_investigation.py`
to include the SSE test.
