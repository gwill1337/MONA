# MONA task template

Copy the relevant prompts into an issue or chat. For a small fix, a
reproducible example and an acceptance criterion are usually enough.

- **Goal** — What should the user be able to do?
- **Current behavior** — How can someone reproduce the issue? What happens?
- **Expected behavior** — What should happen with the same inputs?
- **Scope** — What must stay unchanged?
- **Verification** — Which tests or observable results will confirm success?

## Example task — Health probes during a database outage

Verify that MONA reports itself as unready to accept requests while
continuing to respond to liveness probes during a database outage.

- Simulate the database failure in a test. Leave the actual database running.
- Under the same simulated failure, `GET /health/ready` should return 503
  and `GET /health/live` should return 200 with `{"status": "alive"}`.
- Keep the HTTP contract and Kubernetes configuration unchanged.
- Read `tests/test_probes.py` first. If an existing test covers both probes
  under the same failure, point to it. Otherwise, add the missing assertion
  or test.
- Run `uv run --no-sync pytest -q tests/test_probes.py`.
