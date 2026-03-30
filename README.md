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
- `scripts/`: repo-local operational commands
- `sql/`: frozen PostgreSQL schema
- `tests/`: unit and integration tests
- `docs/`: architecture, contracts, and tracking docs

Common commands:

```bash
python3 scripts/apply_pg_schema.py
python3 scripts/run_service_smoke.py --pretty
python3 scripts/run_gateway_api.py serve --host 0.0.0.0 --port 8000
python3 scripts/run_job_runner_worker.py worker --pool solo
python3 scripts/run_reconcile_cycle.py
python3 scripts/run_source_push.py
```
