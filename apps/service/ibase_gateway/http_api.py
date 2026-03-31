"""FastAPI adapter for the service-side gateway."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ibase.gw import IngestConflictError, IngestPayloadDecodeError, IngestValidationError

from .pydantic_payloads import (
    GatewayPayloadValidationError,
    validate_transport_payload,
    validate_transport_payload_list,
)
from .runtime import GatewayRuntime


class MissingGatewayApiDependencyError(ImportError):
    """Raised when FastAPI is unavailable on the remote service host."""


def _import_fastapi() -> tuple[Any, type[Exception], Any, Any, Any]:
    try:
        from fastapi import Body, FastAPI, Header, HTTPException, status
    except ImportError as exc:
        raise MissingGatewayApiDependencyError(
            "fastapi is required for the iBase gateway HTTP adapter; "
            "install remote service dependencies with `pip install .[service]`."
        ) from exc
    return FastAPI, HTTPException, status, Header, Body


@dataclass(frozen=True)
class GatewayHttpError:
    status_code: int
    detail: str


def map_ingest_exception(exc: Exception) -> GatewayHttpError:
    """Map ingest errors to stable HTTP semantics."""

    if isinstance(exc, (GatewayPayloadValidationError, IngestPayloadDecodeError)):
        return GatewayHttpError(status_code=400, detail=str(exc))
    if isinstance(exc, IngestValidationError):
        return GatewayHttpError(status_code=422, detail=str(exc))
    if isinstance(exc, IngestConflictError):
        return GatewayHttpError(status_code=409, detail=str(exc))
    raise exc


def create_gateway_http_app(runtime: GatewayRuntime) -> Any:
    """Build the remote FastAPI app lazily from a wired runtime."""

    FastAPI, HTTPException, status, Header, Body = _import_fastapi()
    app = FastAPI(title="iBase Gateway", version="0.1.0")

    def _raise_unauthorized(detail: str) -> None:
        raise HTTPException(
            status_code=getattr(status, "HTTP_401_UNAUTHORIZED", 401),
            detail=detail,
        )

    def _assert_authorized(api_key: str | None) -> None:
        expected = runtime.settings.api_key
        if expected is None:
            return
        if api_key != expected:
            _raise_unauthorized("invalid gateway API key")

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {
            "status": "ok",
            "app_name": runtime.settings.app_name.value,
            "deployment_side": runtime.settings.deployment_side.value,
        }

    @app.post("/v1/ingest/chunks")
    async def ingest_chunk(
        payload: object = Body(...),
        x_ibase_api_key: str | None = Header(default=None),
    ) -> dict[str, Any]:
        try:
            _assert_authorized(x_ibase_api_key)
            return runtime.handle_ingest_payload(validate_transport_payload(payload))
        except (
            GatewayPayloadValidationError,
            IngestPayloadDecodeError,
            IngestValidationError,
            IngestConflictError,
        ) as exc:
            error = map_ingest_exception(exc)
            raise HTTPException(status_code=error.status_code, detail=error.detail) from exc

    @app.post("/v1/ingest/chunks:batch")
    async def ingest_chunk_batch(
        payload: object = Body(...),
        x_ibase_api_key: str | None = Header(default=None),
    ) -> dict[str, Any]:
        try:
            _assert_authorized(x_ibase_api_key)
            return runtime.handle_ingest_batch_payload(validate_transport_payload_list(payload))
        except GatewayPayloadValidationError as exc:
            error = map_ingest_exception(exc)
            raise HTTPException(status_code=error.status_code, detail=error.detail) from exc

    return app
