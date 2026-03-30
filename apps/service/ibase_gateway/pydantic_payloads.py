"""Pydantic helpers for the gateway HTTP boundary."""

from __future__ import annotations

from typing import Any


class MissingPydanticDependencyError(ImportError):
    """Raised when the gateway HTTP layer is missing pydantic."""


class GatewayPayloadValidationError(ValueError):
    """Raised when one HTTP payload is not a JSON object."""


def _import_pydantic() -> tuple[Any, type[Exception]]:
    try:
        from pydantic import TypeAdapter, ValidationError
    except ImportError as exc:
        raise MissingPydanticDependencyError(
            "pydantic is required for the iBase gateway HTTP adapter; "
            "install remote service dependencies with `pip install .[service]`."
        ) from exc
    return TypeAdapter, ValidationError


def validate_transport_payload(payload: Any) -> dict[str, Any]:
    """Validate the top-level HTTP payload shape before transport decoding."""

    TypeAdapter, ValidationError = _import_pydantic()
    try:
        return TypeAdapter(dict[str, Any]).validate_python(payload)
    except ValidationError as exc:
        raise GatewayPayloadValidationError("ingest payload must be a JSON object") from exc


def validate_transport_payload_list(payload: Any) -> list[dict[str, Any]]:
    """Validate a batch ingest HTTP payload before transport decoding."""

    TypeAdapter, ValidationError = _import_pydantic()
    try:
        return TypeAdapter(list[dict[str, Any]]).validate_python(payload)
    except ValidationError as exc:
        raise GatewayPayloadValidationError("batch ingest payload must be a JSON array") from exc
