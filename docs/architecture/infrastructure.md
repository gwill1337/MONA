# Infrastructure

The Dockerfiles under `docker/` build the API, Celery worker, MCP service and
React client. The Python service images copy the repository build context into
`/app`. A development bind mount can hide an omitted file in a built image.

Keep `models/ram_trend/ram_trend.npz` in the context. The worker resolves it
relative to `mona_core/boosting.py`. Exclude offline scripts, local model
outputs and benchmark inputs via `.dockerignore`. After changing packaging,
check a freshly built worker image from the repository root.

```sh
docker build -f docker/Dockerfile.celery -t mona-worker:check .
docker run --rm --network none mona-worker:check python -c "from mona_core.boosting import ram_tree; print(ram_tree()[0].shape)"
```

`mona_core/celery_conf.py` routes collection to `collect` and detection and
training to `ml`. Check the worker arguments in the Helm templates if a queue
stops draining. Inspect the Beat deployment for scheduling problems.

`mona-chart/templates/` also contains the API, migration job, database, Redis,
Prometheus and service monitoring resources. Terraform entry points are in
`terraform/main.tf`. For validation commands see the [workflow](../workflow.md).
`make all` includes deployment and requires an explicit deployment request.
