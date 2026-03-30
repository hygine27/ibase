from ibase.shared import (
    AppName,
    DeploymentSide,
    load_gateway_settings,
    load_job_runner_settings,
    load_reconcile_settings,
    load_source_settings,
)


def test_load_source_settings_defaults(monkeypatch):
    monkeypatch.delenv("IBASE_GATEWAY_BASE_URL", raising=False)
    monkeypatch.delenv("IBASE_SOURCE_ROOT", raising=False)
    settings = load_source_settings()

    assert settings.app_name == AppName.IBASE_UPSTREAM
    assert settings.deployment_side == DeploymentSide.SOURCE
    assert settings.gateway_base_url == "http://127.0.0.1:8000"
    assert settings.source_root == "library"


def test_load_gateway_settings_defaults(monkeypatch):
    monkeypatch.delenv("IBASE_GATEWAY_HOST", raising=False)
    monkeypatch.delenv("IBASE_GATEWAY_PORT", raising=False)
    monkeypatch.delenv("IBASE_DENSE_MODEL", raising=False)
    monkeypatch.delenv("IBASE_SPARSE_MODEL", raising=False)
    monkeypatch.delenv("IBASE_DENSE_EMBEDDING_BASE_URL", raising=False)
    monkeypatch.delenv("IBASE_DENSE_EMBEDDING_API_KEY", raising=False)
    monkeypatch.delenv("IBASE_DENSE_VECTOR_SIZE", raising=False)
    monkeypatch.delenv("IBASE_DENSE_EMBEDDING_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("IBASE_SPARSE_MAX_FEATURES", raising=False)
    monkeypatch.delenv("IBASE_EVIDENCE_COLLECTION_NAME", raising=False)
    monkeypatch.delenv("IBASE_SYNC_TASK_NAME", raising=False)
    monkeypatch.delenv("IBASE_SYNC_TASK_QUEUE", raising=False)
    settings = load_gateway_settings()

    assert settings.app_name == AppName.IBASE_GATEWAY
    assert settings.deployment_side == DeploymentSide.SERVICE
    assert settings.host == "127.0.0.1"
    assert settings.port == 8000
    assert settings.dense_model == "text-embedding-3-large"
    assert settings.sparse_model == "bm25-v1"
    assert settings.dense_embedding_base_url == "https://api.openai.com/v1"
    assert settings.dense_embedding_api_key is None
    assert settings.dense_vector_size is None
    assert settings.dense_embedding_timeout_seconds == 60
    assert settings.sparse_max_features == 256
    assert settings.evidence_collection_name == "ibase_evidence_chunks"
    assert settings.sync_task_name == "ibase.job_runner.sync_qdrant_chunk"
    assert settings.sync_task_queue == "ibase.sync_qdrant"


def test_load_job_runner_settings_defaults(monkeypatch):
    monkeypatch.delenv("IBASE_WORKER_CONCURRENCY", raising=False)
    monkeypatch.delenv("IBASE_DENSE_EMBEDDING_BASE_URL", raising=False)
    monkeypatch.delenv("IBASE_DENSE_EMBEDDING_API_KEY", raising=False)
    monkeypatch.delenv("IBASE_DENSE_VECTOR_SIZE", raising=False)
    monkeypatch.delenv("IBASE_DENSE_EMBEDDING_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("IBASE_SPARSE_MAX_FEATURES", raising=False)
    settings = load_job_runner_settings()

    assert settings.app_name == AppName.IBASE_JOB_RUNNER
    assert settings.worker_concurrency == 2
    assert settings.dense_embedding_base_url == "https://api.openai.com/v1"
    assert settings.dense_embedding_api_key is None
    assert settings.dense_vector_size is None
    assert settings.dense_embedding_timeout_seconds == 60
    assert settings.sparse_max_features == 256


def test_load_reconcile_settings_defaults(monkeypatch):
    monkeypatch.delenv("IBASE_RECONCILE_BATCH_SIZE", raising=False)
    monkeypatch.delenv("IBASE_SYNC_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("IBASE_RECONCILE_RECENT_WINDOW_MINUTES", raising=False)
    monkeypatch.delenv("IBASE_POINT_AUDIT_WINDOW_HOURS", raising=False)
    settings = load_reconcile_settings()

    assert settings.app_name == AppName.IBASE_RECONCILE
    assert settings.batch_size == 200
    assert settings.sync_timeout_seconds == 600
    assert settings.reconcile_recent_window_minutes == 60
    assert settings.point_audit_window_hours == 24
