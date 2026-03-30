"""Remote deployment wiring for the service-side gateway."""

from __future__ import annotations

from typing import Any

from ibase.pg import build_psycopg_unit_of_work_factory
from ibase.qd import ProjectionRecipe
from ibase.shared import GatewayAppSettings, configure_logging, load_gateway_settings

from .celery_queue import build_celery_sync_task_queue
from .http_api import create_gateway_http_app
from .runtime import GatewayRuntime, build_gateway_runtime


def build_service_gateway_runtime(settings: GatewayAppSettings) -> GatewayRuntime:
    """Assemble the remote-service runtime from frozen service adapters."""

    return build_gateway_runtime(
        settings,
        unit_of_work_factory=build_psycopg_unit_of_work_factory(settings.database_url),
        task_queue=build_celery_sync_task_queue(
            settings.redis_url,
            app_name=settings.app_name.value,
            task_name=settings.sync_task_name,
            queue_name=settings.sync_task_queue,
        ),
        projection_recipe=ProjectionRecipe(
            dense_model=settings.dense_model,
            sparse_model=settings.sparse_model,
            collection_name=settings.evidence_collection_name,
        ),
    )


def create_gateway_app(settings: GatewayAppSettings | None = None) -> Any:
    """Create the FastAPI app for ASGI deployment on the remote service host."""

    resolved_settings = settings or load_gateway_settings()
    configure_logging(resolved_settings.log_level)
    runtime = build_service_gateway_runtime(resolved_settings)
    return create_gateway_http_app(runtime)
