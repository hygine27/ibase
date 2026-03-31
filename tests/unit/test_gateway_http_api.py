from __future__ import annotations

import asyncio
from dataclasses import replace
from dataclasses import dataclass
from typing import Any

import pytest

import apps.service.ibase_gateway.http_api as gateway_http
from apps.service.ibase_gateway.http_api import create_gateway_http_app, map_ingest_exception
from apps.service.ibase_gateway.pydantic_payloads import GatewayPayloadValidationError
from ibase.gw import IngestConflictError, IngestPayloadDecodeError, IngestValidationError
from ibase.shared import load_gateway_settings


class FakeHTTPException(Exception):
    def __init__(self, *, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class FakeFastAPI:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.routes: dict[tuple[str, str], Any] = {}

    def get(self, path):
        def decorator(handler):
            self.routes[("GET", path)] = handler
            return handler

        return decorator

    def post(self, path):
        def decorator(handler):
            self.routes[("POST", path)] = handler
            return handler

        return decorator


@dataclass
class StubRuntime:
    settings: Any
    response: dict[str, Any] | None = None
    error: Exception | None = None
    last_payload: dict[str, Any] | None = None
    last_batch_payload: list[dict[str, Any]] | None = None

    def handle_ingest_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.last_payload = payload
        if self.error is not None:
            raise self.error
        return dict(self.response or {})

    def handle_ingest_batch_payload(self, payloads: list[dict[str, Any]]) -> dict[str, Any]:
        self.last_batch_payload = payloads
        return {
            "success_count": len(payloads),
            "error_count": 0,
            "results": [{"index": index, "ok": True} for index, _ in enumerate(payloads)],
        }


def test_map_ingest_exception_uses_stable_http_codes():
    assert map_ingest_exception(IngestPayloadDecodeError("bad")).status_code == 400
    assert map_ingest_exception(GatewayPayloadValidationError("bad")).status_code == 400
    assert map_ingest_exception(IngestValidationError("bad")).status_code == 422
    assert map_ingest_exception(IngestConflictError("bad")).status_code == 409


def test_create_gateway_http_app_registers_routes_and_runs_runtime(monkeypatch):
    monkeypatch.setattr(
        gateway_http,
        "_import_fastapi",
        lambda: (
            FakeFastAPI,
            FakeHTTPException,
            object(),
            lambda default=None: default,
            lambda default=...: default,
        ),
    )
    monkeypatch.setattr(
        gateway_http,
        "validate_transport_payload",
        lambda payload: {"validated": True, **payload},
    )
    monkeypatch.setattr(
        gateway_http,
        "validate_transport_payload_list",
        lambda payload: [{"validated": True, **item} for item in payload],
    )
    runtime = StubRuntime(
        settings=load_gateway_settings(),
        response={"chunk_id": "chunk-001", "sync_status": "enqueued"},
    )

    app = create_gateway_http_app(runtime)
    health = asyncio.run(app.routes[("GET", "/healthz")]())
    response = asyncio.run(
        app.routes[("POST", "/v1/ingest/chunks")]({"document": {"doc_id": "doc-001"}})
    )
    batch_response = asyncio.run(
        app.routes[("POST", "/v1/ingest/chunks:batch")]([{"document": {"doc_id": "doc-001"}}])
    )

    assert health["status"] == "ok"
    assert response["chunk_id"] == "chunk-001"
    assert batch_response["success_count"] == 1
    assert runtime.last_payload == {
        "validated": True,
        "document": {"doc_id": "doc-001"},
    }


def test_create_gateway_http_app_maps_ingest_errors_to_http_exception(monkeypatch):
    monkeypatch.setattr(
        gateway_http,
        "_import_fastapi",
        lambda: (
            FakeFastAPI,
            FakeHTTPException,
            object(),
            lambda default=None: default,
            lambda default=...: default,
        ),
    )
    monkeypatch.setattr(
        gateway_http,
        "validate_transport_payload",
        lambda payload: payload,
    )
    runtime = StubRuntime(
        settings=load_gateway_settings(),
        error=IngestConflictError("entity conflict"),
    )
    app = create_gateway_http_app(runtime)

    with pytest.raises(FakeHTTPException) as exc:
        asyncio.run(app.routes[("POST", "/v1/ingest/chunks")]({"chunk": {}}))

    assert exc.value.status_code == 409
    assert exc.value.detail == "entity conflict"


def test_create_gateway_http_app_rejects_invalid_api_key(monkeypatch):
    monkeypatch.setattr(
        gateway_http,
        "_import_fastapi",
        lambda: (
            FakeFastAPI,
            FakeHTTPException,
            object(),
            lambda default=None: default,
            lambda default=...: default,
        ),
    )
    monkeypatch.setattr(gateway_http, "validate_transport_payload", lambda payload: payload)
    runtime = StubRuntime(
        settings=replace(load_gateway_settings(), api_key="secret"),
        response={"chunk_id": "chunk-001"},
    )
    app = create_gateway_http_app(runtime)

    with pytest.raises(FakeHTTPException) as exc:
        asyncio.run(app.routes[("POST", "/v1/ingest/chunks")]({"chunk": {}}, "wrong"))

    assert exc.value.status_code == 401
