from __future__ import annotations

from dataclasses import replace

import apps.service.ibase_job_runner.bootstrap as job_runner_bootstrap
import pytest
from ibase.pg import InMemoryIngestRepository, InMemoryIngestUnitOfWork
from ibase.qd import (
    DenseEmbeddingConfigurationError,
    HashingSparseEmbedder,
    OpenAICompatibleDenseEmbedder,
    SparseEmbedding,
    SparseEmbeddingConfigurationError,
)
from ibase.shared import load_job_runner_settings


class FakeDenseEmbedder:
    vector_size = 3

    def embed(self, text: str) -> list[float]:
        return [0.1, 0.2, 0.3]


class FakeSparseEmbedder:
    def embed(self, text: str) -> SparseEmbedding:
        return SparseEmbedding(indices=(1,), values=(0.5,))


class FakeProjectionWriter:
    def upsert_chunk_projection(self, projection) -> None:
        return None


def _isolated_job_runner_settings(monkeypatch, tmp_path):
    monkeypatch.setenv("IBASE_ENV_FILE", str(tmp_path / "missing.env"))
    monkeypatch.delenv("IBASE_DENSE_EMBEDDING_API_KEY", raising=False)
    monkeypatch.delenv("IBASE_QDRANT_API_KEY", raising=False)
    return load_job_runner_settings()


def test_build_service_job_runner_runtime_wires_remote_adapters(monkeypatch):
    captured: dict[str, object] = {}
    repository = InMemoryIngestRepository()
    projection_writer = FakeProjectionWriter()

    def fake_unit_of_work_factory(database_url: str):
        captured["database_url"] = database_url
        return lambda: InMemoryIngestUnitOfWork(repository)

    def fake_writer_builder(qdrant_url: str, *, qdrant_api_key, dense_embedder, sparse_embedder):
        captured["qdrant_url"] = qdrant_url
        captured["qdrant_api_key"] = qdrant_api_key
        captured["dense_embedder"] = dense_embedder
        captured["sparse_embedder"] = sparse_embedder
        return projection_writer

    monkeypatch.setattr(
        job_runner_bootstrap,
        "build_psycopg_unit_of_work_factory",
        fake_unit_of_work_factory,
    )
    monkeypatch.setattr(
        job_runner_bootstrap,
        "build_qdrant_projection_writer",
        fake_writer_builder,
    )
    settings = load_job_runner_settings()
    dense_embedder = FakeDenseEmbedder()
    sparse_embedder = FakeSparseEmbedder()

    runtime = job_runner_bootstrap.build_service_job_runner_runtime(
        settings,
        dense_embedder=dense_embedder,
        sparse_embedder=sparse_embedder,
    )

    assert runtime.settings is settings
    assert captured["database_url"] == settings.database_url
    assert captured["qdrant_url"] == settings.qdrant_url
    assert captured["qdrant_api_key"] == settings.qdrant_api_key
    assert captured["dense_embedder"] is dense_embedder
    assert captured["sparse_embedder"] is sparse_embedder
    assert runtime.sync_service.projection_writer is projection_writer
    assert runtime.sync_service.projection_recipe.dense_model == settings.dense_model
    assert runtime.sync_service.projection_recipe.sparse_model == settings.sparse_model
    assert runtime.sync_service.projection_recipe.collection_name == (
        settings.evidence_collection_name
    )


def test_create_job_runner_runtime_loads_settings_and_configures_logging(monkeypatch):
    captured: dict[str, object] = {}
    settings = load_job_runner_settings()

    monkeypatch.setattr(job_runner_bootstrap, "load_job_runner_settings", lambda: settings)
    monkeypatch.setattr(
        job_runner_bootstrap,
        "configure_logging",
        lambda level: captured.setdefault("log_level", level),
    )
    monkeypatch.setattr(
        job_runner_bootstrap,
        "build_service_job_runner_runtime",
        lambda resolved_settings, *, dense_embedder, sparse_embedder: captured.update(
            {
                "settings": resolved_settings,
                "dense_embedder": dense_embedder,
                "sparse_embedder": sparse_embedder,
            }
        )
        or "runtime",
    )
    dense_embedder = FakeDenseEmbedder()
    sparse_embedder = FakeSparseEmbedder()

    runtime = job_runner_bootstrap.create_job_runner_runtime(
        dense_embedder=dense_embedder,
        sparse_embedder=sparse_embedder,
    )

    assert runtime == "runtime"
    assert captured["settings"] is settings
    assert captured["log_level"] == settings.log_level
    assert captured["dense_embedder"] is dense_embedder
    assert captured["sparse_embedder"] is sparse_embedder


def test_build_default_dense_embedder_uses_settings_and_known_vector_size(monkeypatch, tmp_path):
    settings = replace(
        _isolated_job_runner_settings(monkeypatch, tmp_path),
        dense_embedding_api_key="secret",
    )

    embedder = job_runner_bootstrap.build_default_dense_embedder(settings)

    assert isinstance(embedder, OpenAICompatibleDenseEmbedder)
    assert embedder.model == settings.dense_model
    assert embedder.api_key == "secret"
    assert embedder.vector_size == 3072


def test_build_default_dense_embedder_requires_api_key(monkeypatch, tmp_path):
    settings = _isolated_job_runner_settings(monkeypatch, tmp_path)

    with pytest.raises(DenseEmbeddingConfigurationError, match="IBASE_DENSE_EMBEDDING_API_KEY"):
        job_runner_bootstrap.build_default_dense_embedder(settings)


def test_build_default_sparse_embedder_supports_bm25_v1(monkeypatch, tmp_path):
    settings = _isolated_job_runner_settings(monkeypatch, tmp_path)

    embedder = job_runner_bootstrap.build_default_sparse_embedder(settings)

    assert isinstance(embedder, HashingSparseEmbedder)
    assert embedder.max_features == settings.sparse_max_features


def test_build_default_sparse_embedder_rejects_unknown_model(monkeypatch, tmp_path):
    settings = replace(
        _isolated_job_runner_settings(monkeypatch, tmp_path),
        sparse_model="splade-v1",
    )

    with pytest.raises(SparseEmbeddingConfigurationError, match="unsupported sparse model"):
        job_runner_bootstrap.build_default_sparse_embedder(settings)


def test_create_service_job_runner_celery_app_wires_runtime_handler(monkeypatch):
    captured: dict[str, object] = {}
    settings = load_job_runner_settings()

    class FakeRuntime:
        def __init__(self):
            self.settings = settings

        def handle_sync_message(self, message):
            captured["message"] = message
            return {"status": "ok"}

    monkeypatch.setattr(
        job_runner_bootstrap,
        "create_job_runner_runtime",
        lambda settings=None, dense_embedder=None, sparse_embedder=None: FakeRuntime(),
    )
    monkeypatch.setattr(
        job_runner_bootstrap,
        "build_job_runner_celery_app",
        lambda resolved_settings, *, sync_handler: captured.update(
            {
                "settings": resolved_settings,
                "sync_handler": sync_handler,
            }
        )
        or "celery-app",
    )

    app = job_runner_bootstrap.create_service_job_runner_celery_app()

    assert app == "celery-app"
    assert captured["settings"] is settings
    assert callable(captured["sync_handler"])
