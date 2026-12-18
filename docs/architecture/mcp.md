# MCP server

`mcp/main.py` imports tool and resource modules and builds the SSE application.
`mcp/auth.py` checks the HTTP bearer token against a stored API key hash.
The browser's session cookie and MCP API keys have different lifecycles.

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
