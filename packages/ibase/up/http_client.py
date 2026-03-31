"""Source-side HTTP client for pushing normalized chunks to IB-GW."""

from __future__ import annotations

from dataclasses import dataclass
import json
import socket
from typing import Any, Iterable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from ibase.contracts import ChunkPushRequest
from ibase.gw import encode_chunk_push_request


class GatewayPushError(RuntimeError):
    """Raised when the source-side gateway push fails."""


def is_gateway_timeout_error(exc: BaseException) -> bool:
    """Return True when the failure is a timeout that can be retried safely."""

    if isinstance(exc, (TimeoutError, socket.timeout)):
        return True
    return isinstance(exc, GatewayPushError) and "timed out" in str(exc).lower()


@dataclass
class GatewayPushClient:
    """Thin stdlib HTTP client for pushing one or more chunk requests."""

    base_url: str
    api_key: str | None = None
    timeout_seconds: int = 30

    def push_chunk(self, request: ChunkPushRequest) -> dict[str, Any]:
        return self._post_json(
            "/v1/ingest/chunks",
            encode_chunk_push_request(request),
        )

    def push_batch(self, requests: Iterable[ChunkPushRequest]) -> dict[str, Any]:
        return self._post_json(
            "/v1/ingest/chunks:batch",
            [encode_chunk_push_request(request) for request in requests],
        )

    def _post_json(self, path: str, payload: Any) -> dict[str, Any]:
        body = json.dumps(payload, ensure_ascii=True).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
        }
        if self.api_key is not None:
            headers["X-IBASE-API-Key"] = self.api_key
        request = Request(
            url=f"{self.base_url.rstrip('/')}{path}",
            data=body,
            headers=headers,
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise GatewayPushError(
                f"gateway returned HTTP {exc.code}: {detail or exc.reason}"
            ) from exc
        except (TimeoutError, socket.timeout) as exc:
            raise GatewayPushError("gateway request timed out") from exc
        except URLError as exc:
            raise GatewayPushError(f"gateway request failed: {exc.reason}") from exc
