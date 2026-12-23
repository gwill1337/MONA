# MCP server

`mcp/main.py` imports tool and resource modules and builds the SSE application.
`mcp/auth.py` checks the HTTP bearer token against a stored API key hash.
The browser's session cookie and MCP API keys have different lifecycles.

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

## Example change to a device field

1. Trace the database model in `mona_core/db.py`, the input validator in
   `mona_core/validators.py` and the API routes in `mona_core/routers/devices.py`.
2. Inspect `mcp/devices.py` separately. It opens database sessions directly,
   constructs output fields and validates inputs. HTTP middleware changes
   alone do not update this tool.
3. Check `mcp/resources.py` and client examples for changed field names.
   Verify the response with a test API key and confirm unauthorized HTTP
   requests receive 401. Keep tokens out of logs and fixtures.

The HTTP device tests cover shared behavior. Run a separate MCP smoke test
when changing tool registration, transport or authentication.
