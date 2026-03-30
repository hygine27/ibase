"""Service-side gateway runtime wiring."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from ibase.gw import (
    GatewayIngestService,
    IngestConflictError,
    IngestPayloadDecodeError,
    IngestValidationError,
)
from ibase.gw.transport import decode_chunk_push_request, encode_ingest_result
from ibase.gw.ingest_service import SyncTaskQueue
from ibase.pg import IngestUnitOfWork
from ibase.qd import ProjectionRecipe
from ibase.shared import GatewayAppSettings


@dataclass
class GatewayRuntime:
    """Thin app-layer runtime wrapper around gateway services."""

    settings: GatewayAppSettings
    ingest_service: GatewayIngestService

    def handle_ingest_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        request = decode_chunk_push_request(payload)
        result = self.ingest_service.ingest_chunk(request)
        return encode_ingest_result(result)

    def handle_ingest_batch_payload(self, payloads: list[dict[str, Any]]) -> dict[str, Any]:
        results: list[dict[str, Any]] = []
        success_count = 0
        for index, payload in enumerate(payloads):
            try:
                results.append(
                    {
                        "index": index,
                        "ok": True,
                        "result": self.handle_ingest_payload(payload),
                    }
                )
                success_count += 1
            except (
                IngestPayloadDecodeError,
                IngestValidationError,
                IngestConflictError,
            ) as exc:
                results.append(
                    {
                        "index": index,
                        "ok": False,
                        "error_type": type(exc).__name__,
                        "detail": str(exc),
                    }
                )
        return {
            "success_count": success_count,
            "error_count": len(payloads) - success_count,
            "results": results,
        }


def build_gateway_runtime(
    settings: GatewayAppSettings,
    *,
    unit_of_work_factory: Callable[[], IngestUnitOfWork],
    task_queue: SyncTaskQueue,
    projection_recipe: ProjectionRecipe,
) -> GatewayRuntime:
    """Build a gateway runtime with injectable dependencies.

    The app layer remains a thin adapter so remote service deployment can swap in
    real PostgreSQL / Redis implementations without touching ingest business logic.
    """

    return GatewayRuntime(
        settings=settings,
        ingest_service=GatewayIngestService(
            unit_of_work_factory=unit_of_work_factory,
            task_queue=task_queue,
            projection_recipe=projection_recipe,
        ),
    )
