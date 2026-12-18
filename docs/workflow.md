# MONA development workflow

Start with the [architecture guide](../ARCHITECTURE.md) and the closest
existing test. Use the [task template](task.md) to clarify acceptance criteria
when needed.

## Implement a feature

Describe one successful scenario and one edge case. Identify the entry points
and consumers of the affected data. Add tests, implement the change, and
verify both scenarios. If the database schema changes, test the migration
and check compatibility with existing records.

## Fix a bug

Reproduce the bug in a test. Confirm that the test fails for the expected
reason. Make the smallest change that fixes the bug, rerun the test, and
check related scenarios.

## Review a change

Check the affected code paths, access controls, data formats, and failure
handling. For each finding, include the file and line, the conditions that
trigger the issue, and the observable impact. List gaps in test coverage
separately.

## Measure performance

Choose a metric and an acceptable threshold before editing. Compare the
baseline and the new version using the same inputs, parameters, and number
of runs. Record the versions, command, input size, median, and spread.
For detector changes, measure false positives and false negatives alongside
runtime.

Run the [detector smoke benchmark](../benchmarks/README.md) from the repository
root before and after changing detection logic.

```sh
uv run --no-sync python -m benchmarks.run
```

The default suite checks five fixed scenarios and prints median timings.
Use the [paired quality evaluation](../benchmarks/README.md#synthetic-quality-evaluation)
to compare recall, false openings per device-week and detection delays.

```sh
uv run --no-sync python -m benchmarks.run --suite quality
uv run --no-sync python -m benchmarks.run --suite full --detector both --split validation --seed 42
```

Keep the same seed, split and scenario definitions across revisions.
Use validation for iteration and reserve the holdout split for a frozen
candidate. Record the revision and any change in the evaluation protocol.

Keep reproducible checks in `benchmarks/`. When adding a new source file,
allow it explicitly in the root `.gitignore` and confirm it appears in
`git status`. Save optional reports in the ignored `benchmarks/results/`
directory. Keep training code and the shipped artifact together in
[models/ram_trend/](../models/ram_trend/README.md). Neither training nor
the benchmark requires the archived experiments.

## Secrets and deployment

Keep `.env` contents, private keys, and Terraform state out of output.
Use `env.example` for examples. Deploy only on explicit request.
In MONA, `make all` runs `terraform apply -auto-approve`.

## Verify changes

Run the relevant commands from the repository root.

### Python

```sh
uv sync --frozen --group ci
uv run --no-sync python scripts/check.py
```

For a shorter feedback loop, run a single file or test.

```sh
uv run --no-sync pytest -q tests/test_probes.py
```

### Frontend

```sh
npm ci --prefix frontend
npm run lint --prefix frontend
npm run build --prefix frontend
```

### Helm

```sh
helm lint ./mona-chart
```

### Terraform

```sh
terraform -chdir=terraform fmt -check -recursive
terraform -chdir=terraform init -backend=false
terraform -chdir=terraform validate
```

## Before finishing

Review the diff and any new files. Summarize what changed and which checks
passed. Explain any failures or skipped checks.
