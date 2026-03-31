# ibase

iBase is a standalone evidence indexing system with:

- source-side upstream normalization and push
- service-side gateway ingest
- asynchronous job-runner projection sync
- reconcile and timeout recovery
- PostgreSQL truth storage and Qdrant projection storage

Repository layout:

- `apps/`: process entrypoints
- `packages/ibase/`: core implementation
- `deploy/`: deployment examples and install manifests
- `scripts/`: repo-local operational commands
- `sql/`: frozen PostgreSQL schema
- `tests/`: unit and integration tests
- `docs/`: architecture, contracts, and tracking docs

Service runtime / operations:

- [docs/service-operations.md](/home/yh/.openclaw/workspace/projects/ibase/docs/service-operations.md)

Service-side setup:

```bash
conda create -n ibase-service python=3.12 pip
conda activate ibase-service
cat deploy/service/install.txt
pip install -e '.[service]'
cp deploy/service/.env.example .env
```

Service-side runtime shape:

- `PostgreSQL`: truth store, must be reachable from `IBASE_DATABASE_URL`
- `Qdrant`: vector store, must be reachable from `IBASE_QDRANT_URL`
- `Redis`: Celery broker/backend, must be reachable from `IBASE_REDIS_URL`
- `gateway`: long-running HTTP ingest service
- `job-runner`: long-running Celery worker that consumes projection sync tasks
- `reconcile`: periodic maintenance cycle triggered by a `systemd` timer

Worker concurrency is controlled by `IBASE_WORKER_CONCURRENCY` in repo-root `.env`.

Recommended service deployment:

```bash
bash deploy/service/systemd/install_user_units.sh
systemctl --user enable --now ibase-gateway.service
systemctl --user enable --now ibase-job-runner.service
systemctl --user enable --now ibase-reconcile.timer
loginctl enable-linger "$USER"
```

Notes:

- the repo ships `systemd --user` units in `deploy/service/systemd/`
- those units assume this checkout path: `~/.openclaw/workspace/projects/ibase`
- those units assume this interpreter path by default: `~/miniconda3/envs/ibase-test/bin/python`
- if your conda env path differs, edit the `ExecStart=` line in the copied units under `~/.config/systemd/user/`
- `run_reconcile_cycle.py` remains a one-shot maintenance command; the timer wraps it
- `run_service_smoke.py` is only for validation and should not be kept running
- `run_source_push.py` belongs on the source/local side, not the service host

Common commands:

```bash
python3 scripts/apply_pg_schema.py
python3 scripts/run_service_smoke.py --pretty
systemctl --user status ibase-gateway.service
systemctl --user status ibase-job-runner.service
systemctl --user status ibase-reconcile.timer
journalctl --user -u ibase-gateway.service -f
journalctl --user -u ibase-job-runner.service -f
```

Manual fallback commands:

```bash
python3 scripts/run_gateway_api.py serve
python3 scripts/run_job_runner_worker.py worker
python3 scripts/run_reconcile_cycle.py
```

Source-side commands:

```bash
conda create -n ibase-source python=3.12 pip
conda activate ibase-source
cat deploy/source/install.txt
pip install -e .
cp deploy/source/.env.example .env
python3 scripts/run_source_push.py
```

Configuration notes:

- Repo-root `.env` is loaded automatically by all entrypoints via `python-dotenv`
- Set `IBASE_ENV_FILE=/abs/path/to/file.env` to use a non-default config file
- Process environment variables still override values loaded from `.env`
- Qdrant authentication, when enabled, should be provided via `IBASE_QDRANT_API_KEY`
- Redis authentication, when enabled, should be encoded directly in `IBASE_REDIS_URL`
