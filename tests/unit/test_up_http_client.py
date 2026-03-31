from __future__ import annotations

from io import BytesIO
import json

import pytest

import ibase.up.http_client as up_http
from ibase.up import GatewayPushClient, GatewayPushError

from test_jr_sync_service import _build_request


class FakeResponse:
    def __init__(self, payload: dict[str, object]):
        self.payload = payload

    def read(self):
        return json.dumps(self.payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return None


def test_gateway_push_client_posts_json_and_api_key(monkeypatch):
    captured: dict[str, object] = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["headers"] = dict(request.header_items())
        captured["body"] = json.loads(request.data.decode("utf-8"))
        captured["timeout"] = timeout
        return FakeResponse({"status": "ok"})

    monkeypatch.setattr(up_http, "urlopen", fake_urlopen)
    client = GatewayPushClient("http://gateway.service:8000", api_key="secret")

    response = client.push_chunk(_build_request())

    assert response["status"] == "ok"
    assert captured["url"].endswith("/v1/ingest/chunks")
    normalized_headers = {key.lower(): value for key, value in captured["headers"].items()}
    assert normalized_headers["x-ibase-api-key"] == "secret"
    assert captured["body"]["chunk"]["chunk_id"] == "chunk-001"


def test_gateway_push_client_raises_clear_error_on_http_failure(monkeypatch):
    class FakeHTTPError(Exception):
        code = 401
        reason = "Unauthorized"

        def read(self):
            return b"bad key"

    def fake_urlopen(request, timeout):
        raise up_http.HTTPError(
            request.full_url,
            401,
            "Unauthorized",
            hdrs=None,
            fp=BytesIO(b"bad key"),
        )

    monkeypatch.setattr(up_http, "urlopen", fake_urlopen)
    client = GatewayPushClient("http://gateway.service:8000", api_key="bad")

    with pytest.raises(GatewayPushError, match="HTTP 401"):
        client.push_chunk(_build_request())


def test_gateway_push_client_wraps_timeout_error(monkeypatch):
    def fake_urlopen(request, timeout):
        raise TimeoutError("timed out")

    monkeypatch.setattr(up_http, "urlopen", fake_urlopen)
    client = GatewayPushClient("http://gateway.service:8000", api_key="secret")

    with pytest.raises(GatewayPushError, match="timed out"):
        client.push_chunk(_build_request())
