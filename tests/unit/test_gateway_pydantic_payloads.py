from __future__ import annotations

import pytest

import apps.service.ibase_gateway.pydantic_payloads as pydantic_payloads
from apps.service.ibase_gateway.pydantic_payloads import (
    GatewayPayloadValidationError,
    validate_transport_payload,
    validate_transport_payload_list,
)


class FakeValidationError(Exception):
    pass


class FakeTypeAdapter:
    def __init__(self, annotation):
        self.annotation = annotation

    def validate_python(self, payload):
        if isinstance(payload, list):
            if any(not isinstance(item, dict) for item in payload):
                raise FakeValidationError("not an array of objects")
            return [{"validated": True, **item} for item in payload]
        if not isinstance(payload, dict):
            raise FakeValidationError("not an object")
        return {"validated": True, **payload}


def test_validate_transport_payload_accepts_json_object(monkeypatch):
    monkeypatch.setattr(
        pydantic_payloads,
        "_import_pydantic",
        lambda: (FakeTypeAdapter, FakeValidationError),
    )

    validated = validate_transport_payload({"chunk": {"chunk_id": "chunk-001"}})

    assert validated["validated"] is True
    assert validated["chunk"]["chunk_id"] == "chunk-001"


def test_validate_transport_payload_rejects_non_object(monkeypatch):
    monkeypatch.setattr(
        pydantic_payloads,
        "_import_pydantic",
        lambda: (FakeTypeAdapter, FakeValidationError),
    )

    with pytest.raises(GatewayPayloadValidationError, match="JSON object"):
        validate_transport_payload(["bad"])


def test_validate_transport_payload_list_accepts_json_array(monkeypatch):
    monkeypatch.setattr(
        pydantic_payloads,
        "_import_pydantic",
        lambda: (FakeTypeAdapter, FakeValidationError),
    )

    validated = validate_transport_payload_list([{"chunk": {"chunk_id": "chunk-001"}}])

    assert validated[0]["validated"] is True


def test_validate_transport_payload_list_rejects_non_array(monkeypatch):
    monkeypatch.setattr(
        pydantic_payloads,
        "_import_pydantic",
        lambda: (FakeTypeAdapter, FakeValidationError),
    )

    with pytest.raises(GatewayPayloadValidationError, match="JSON array"):
        validate_transport_payload_list("bad")
