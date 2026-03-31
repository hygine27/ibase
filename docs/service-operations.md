# Service Operations

This document describes the service-side jobs/processes of iBase, what each one does, how they are started, and how to verify that they are healthy.

## Scope

This document only covers the service host side:

- `gateway`
- `job-runner`
- `reconcile`
- the external dependencies they rely on:
  - PostgreSQL
  - Qdrant
  - Redis

It does not cover source-side push jobs such as `run_source_push_window.py` except where they interact with the service chain.

## Service Chain

The write path is:

```text
source push job
  -> gateway
  -> PostgreSQL truth write
  -> enqueue sync task into Redis
  -> job-runner consumes queue
  -> Qdrant point upsert
  -> reconcile periodically repairs drift / timeout / missing points
```

This means:

- `source job success` only means the source-side push reached `gateway` successfully
- it does not mean Qdrant projection is already finished
- Qdrant completion depends on `job-runner` consuming the queue

## External Dependencies

These are not owned by iBase itself, but must be reachable from the service host through repo-root `.env`:

- `PostgreSQL`
  - truth store
  - configured by `IBASE_DATABASE_URL`
- `Qdrant`
  - projection / vector store
  - configured by `IBASE_QDRANT_URL`
  - auth configured by `IBASE_QDRANT_API_KEY`
- `Redis`
  - Celery broker/backend
  - configured by `IBASE_REDIS_URL`

## Jobs And Services

### 1. Gateway

Logical name:
- `gateway`

Systemd unit:
- `ibase-gateway.service`

Repo entrypoint:
- `scripts/run_gateway_api.py serve`

Responsibility:
- receive normalized chunk push requests from source-side jobs
- validate payloads
- write truth data into PostgreSQL
- create/update `qdrant_sync_state`
- enqueue async sync work into Redis

What it does not do:
- it does not write Qdrant directly
- it does not complete the whole projection chain synchronously

Health check:
- `GET /healthz`

Typical check:

```bash
curl -sS http://127.0.0.1:5001/healthz
```

Expected result:

```json
{"status":"ok","app_name":"ibase_gateway","deployment_side":"service"}
```

### 2. Job Runner

Logical name:
- `job-runner`

Systemd unit:
- `ibase-job-runner.service`

Repo entrypoint:
- `scripts/run_job_runner_worker.py worker`

Responsibility:
- consume `sync_qdrant` tasks from Redis / Celery
- claim chunk sync ownership in PostgreSQL
- build dense + sparse projection
- write point payload/vector into Qdrant
- update `qdrant_sync_state`
- record sync pipeline runs / failure outcomes

Important runtime note:
- this is the component that makes Qdrant continue changing after a source push job has already finished

Worker concurrency:
- controlled by `IBASE_WORKER_CONCURRENCY` in repo-root `.env`
- current deployment uses process-based Celery worker concurrency
- changing concurrency requires restarting `ibase-job-runner.service`

### 3. Reconcile

Logical name:
- `reconcile`

Systemd timer:
- `ibase-reconcile.timer`

Triggered service:
- `ibase-reconcile.service`

Repo entrypoint:
- `scripts/run_reconcile_cycle.py`

Responsibility:
- reclaim stuck `syncing` work after timeout
- close dangling running pipeline runs when reclaiming timeout work
- sweep recent sync-state rows for drift
- repair missing / stale / inconsistent projection state

Important runtime note:
- this is a periodic one-shot maintenance job
- it is not a permanent HTTP server
- the timer triggers the one-shot service repeatedly

## Recommended Deployment Mode

Use `systemd --user`.

Do not keep these processes attached to:

- Codex session
- interactive shell
- `nohup` fallback unless debugging temporarily

Reason:
- terminal-bound processes die when the parent shell/session exits
- `systemd --user` keeps lifecycle, restart policy, and logs in one place

## Installed User Units

The repo ships:

- [deploy/service/systemd/ibase-gateway.service](/home/yh/.openclaw/workspace/projects/ibase/deploy/service/systemd/ibase-gateway.service)
- [deploy/service/systemd/ibase-job-runner.service](/home/yh/.openclaw/workspace/projects/ibase/deploy/service/systemd/ibase-job-runner.service)
- [deploy/service/systemd/ibase-reconcile.service](/home/yh/.openclaw/workspace/projects/ibase/deploy/service/systemd/ibase-reconcile.service)
- [deploy/service/systemd/ibase-reconcile.timer](/home/yh/.openclaw/workspace/projects/ibase/deploy/service/systemd/ibase-reconcile.timer)
- [deploy/service/systemd/install_user_units.sh](/home/yh/.openclaw/workspace/projects/ibase/deploy/service/systemd/install_user_units.sh)

Install them:

```bash
cd ~/.openclaw/workspace/projects/ibase
bash deploy/service/systemd/install_user_units.sh
```

Enable and start:

```bash
systemctl --user enable --now ibase-gateway.service
systemctl --user enable --now ibase-job-runner.service
systemctl --user enable --now ibase-reconcile.timer
```

Keep them alive after logout:

```bash
loginctl enable-linger "$USER"
```

## Runtime Configuration

All three service-side jobs load repo-root `.env`.

Key fields:

- `IBASE_DATABASE_URL`
- `IBASE_QDRANT_URL`
- `IBASE_QDRANT_API_KEY`
- `IBASE_REDIS_URL`
- `IBASE_GATEWAY_HOST`
- `IBASE_GATEWAY_PORT`
- `IBASE_GATEWAY_BASE_URL`
- `IBASE_DENSE_MODEL`
- `IBASE_DENSE_EMBEDDING_BASE_URL`
- `IBASE_DENSE_EMBEDDING_API_KEY`
- `IBASE_WORKER_CONCURRENCY`

Operational note:
- `gateway` uses `.env` for bind host/port and downstream dependency addresses
- `job-runner` uses `.env` for broker, DB, Qdrant, embedding config, and worker concurrency
- `reconcile` uses `.env` for DB, Qdrant, and reconcile timing knobs

## How To Check Health

### Gateway

```bash
systemctl --user status ibase-gateway.service
curl -sS http://127.0.0.1:5001/healthz
journalctl --user -u ibase-gateway.service -f
```

### Job Runner

```bash
systemctl --user status ibase-job-runner.service
journalctl --user -u ibase-job-runner.service -f
```

Healthy signs:

- service is `active (running)`
- logs show `Task ... received`
- logs show `ForkPoolWorker-*` or worker task success logs
- no continuous crash/restart loop

### Reconcile

```bash
systemctl --user status ibase-reconcile.timer
systemctl --user status ibase-reconcile.service
journalctl --user -u ibase-reconcile.service -n 50 --no-pager
```

Healthy signs:

- timer is `active`
- service runs periodically and exits cleanly
- no repeated timeout-reclaim failures

## How To Judge Whether Qdrant Sync Is Fully Finished

Do not use only Cronicle/source job success as the completion signal.

Use these checks instead:

1. Redis queue length should be zero
2. `qdrant_sync_state` should no longer contain active states such as:
   - `pending`
   - `enqueued`
   - `syncing`
   - `stale`

Practical check:

```bash
/home/yh/miniconda3/envs/ibase-test/bin/python - <<'PY'
from pathlib import Path
import redis
import psycopg

vals = {}
for line in Path('.env').read_text().splitlines():
    line = line.strip()
    if not line or line.startswith('#') or '=' not in line:
        continue
    k, v = line.split('=', 1)
    vals[k] = v

r = redis.Redis.from_url(vals['IBASE_REDIS_URL'])
print('queue_len =', r.llen('ibase.sync_qdrant'))

with psycopg.connect(vals['IBASE_DATABASE_URL']) as conn:
    with conn.cursor() as cur:
        cur.execute(
            '''
            select sync_status, count(*)
            from qdrant_sync_state
            group by sync_status
            order by sync_status
            '''
        )
        print(cur.fetchall())
PY
```

Interpretation:

- if `queue_len = 0` and only `synced` remains, async projection is basically done
- if `failed` exists, it still needs manual review even when queue is empty

## Manual Fallback Commands

These are only for temporary debugging, not recommended steady-state deployment:

```bash
python3 scripts/run_gateway_api.py serve
python3 scripts/run_job_runner_worker.py worker
python3 scripts/run_reconcile_cycle.py
```

## Common Operational Changes

### Change worker concurrency

Edit repo-root `.env`:

```env
IBASE_WORKER_CONCURRENCY=3
```

Then restart:

```bash
systemctl --user restart ibase-job-runner.service
```

### Restart all service-side jobs

```bash
systemctl --user restart ibase-gateway.service
systemctl --user restart ibase-job-runner.service
systemctl --user restart ibase-reconcile.timer
```

### Stop all service-side jobs

```bash
systemctl --user stop ibase-gateway.service
systemctl --user stop ibase-job-runner.service
systemctl --user stop ibase-reconcile.timer
```
