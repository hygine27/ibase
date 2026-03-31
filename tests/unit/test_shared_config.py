from pathlib import Path

from ibase.shared import (
    AppName,
    DEFAULT_ENV_FILE,
    DeploymentSide,
    load_gateway_settings,
    load_job_runner_settings,
    load_reconcile_settings,
    load_source_settings,
)


def test_load_source_settings_defaults(monkeypatch, tmp_path):
    monkeypatch.setenv("IBASE_ENV_FILE", str(tmp_path / "missing.env"))
    monkeypatch.delenv("IBASE_GATEWAY_BASE_URL", raising=False)
    monkeypatch.delenv("IBASE_GATEWAY_HOST", raising=False)
    monkeypatch.delenv("IBASE_GATEWAY_PORT", raising=False)
    monkeypatch.delenv("IBASE_SOURCE_ROOT", raising=False)
    monkeypatch.delenv("IBASE_UPSTREAM_PUSH_TIMEOUT_SECONDS", raising=False)
    settings = load_source_settings()

    assert settings.app_name == AppName.IBASE_UPSTREAM
    assert settings.deployment_side == DeploymentSide.SOURCE
    assert settings.gateway_base_url == "http://127.0.0.1:8000"
    assert settings.source_root == "library"
    assert settings.push_batch_size == 10
    assert settings.push_timeout_seconds == 120


def test_load_source_settings_derives_gateway_base_url_from_service_host_and_port(
    monkeypatch,
    tmp_path,
):
    env_path = tmp_path / "shared.env"
    env_path.write_text(
        "\n".join(
            [
                "IBASE_GATEWAY_HOST=0.0.0.0",
                "IBASE_GATEWAY_PORT=5001",
                "",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("IBASE_ENV_FILE", str(env_path))
    monkeypatch.delenv("IBASE_GATEWAY_BASE_URL", raising=False)
    monkeypatch.delenv("IBASE_GATEWAY_HOST", raising=False)
    monkeypatch.delenv("IBASE_GATEWAY_PORT", raising=False)

    settings = load_source_settings()

    assert settings.gateway_base_url == "http://127.0.0.1:5001"


def test_load_gateway_settings_defaults(monkeypatch, tmp_path):
    monkeypatch.setenv("IBASE_ENV_FILE", str(tmp_path / "missing.env"))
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


def test_load_job_runner_settings_defaults(monkeypatch, tmp_path):
    monkeypatch.setenv("IBASE_ENV_FILE", str(tmp_path / "missing.env"))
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


def test_load_reconcile_settings_defaults(monkeypatch, tmp_path):
    monkeypatch.setenv("IBASE_ENV_FILE", str(tmp_path / "missing.env"))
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


def test_load_gateway_settings_from_explicit_env_file(monkeypatch, tmp_path):
    env_path = tmp_path / "service.env"
    env_path.write_text(
        "\n".join(
            [
                "IBASE_GATEWAY_HOST=0.0.0.0",
                "IBASE_GATEWAY_PORT=8100",
                "IBASE_DATABASE_URL=postgresql://example/service",
                "",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("IBASE_ENV_FILE", str(env_path))
    monkeypatch.delenv("IBASE_GATEWAY_HOST", raising=False)
    monkeypatch.delenv("IBASE_GATEWAY_PORT", raising=False)
    monkeypatch.delenv("IBASE_DATABASE_URL", raising=False)

    settings = load_gateway_settings()

    assert settings.host == "0.0.0.0"
    assert settings.port == 8100
    assert settings.database_url == "postgresql://example/service"


def test_process_env_overrides_loaded_env_file(monkeypatch, tmp_path):
    env_path = tmp_path / "service.env"
    env_path.write_text("IBASE_GATEWAY_PORT=8100\n", encoding="utf-8")
    monkeypatch.setenv("IBASE_ENV_FILE", str(env_path))
    monkeypatch.setenv("IBASE_GATEWAY_PORT", "8200")

    settings = load_gateway_settings()

    assert settings.port == 8200


def test_missing_default_env_file_is_allowed(monkeypatch, tmp_path):
    missing_env_path = tmp_path / "missing.env"
    monkeypatch.setenv("IBASE_ENV_FILE", str(missing_env_path))
    monkeypatch.delenv("IBASE_GATEWAY_HOST", raising=False)

    settings = load_gateway_settings()

    assert settings.host == "127.0.0.1"


def test_default_env_file_constant_points_to_repo_root():
    assert DEFAULT_ENV_FILE == Path(__file__).resolve().parents[2] / ".env"


def test_blank_optional_and_int_env_values_fall_back_cleanly(monkeypatch, tmp_path):
    env_path = tmp_path / "service.env"
    env_path.write_text(
        "\n".join(
            [
                "IBASE_DENSE_VECTOR_SIZE=",
                "IBASE_DENSE_EMBEDDING_API_KEY=",
                "",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("IBASE_ENV_FILE", str(env_path))

    settings = load_gateway_settings()

    assert settings.dense_vector_size is None
    assert settings.dense_embedding_api_key is None
