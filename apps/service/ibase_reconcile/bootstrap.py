"""Remote deployment wiring for the service-side reconcile app."""

from __future__ import annotations

from ibase.pg import build_psycopg_unit_of_work_factory
from ibase.qd import ProjectionRecipe, build_qdrant_point_inspector
from ibase.shared import ReconcileAppSettings, configure_logging, load_reconcile_settings

from .runtime import ReconcileRuntime, build_reconcile_runtime


def build_service_reconcile_runtime(settings: ReconcileAppSettings) -> ReconcileRuntime:
    """Assemble the remote reconcile runtime from frozen adapters."""

    return build_reconcile_runtime(
        settings,
        unit_of_work_factory=build_psycopg_unit_of_work_factory(settings.database_url),
        projection_recipe=ProjectionRecipe(
            dense_model=settings.dense_model,
            sparse_model=settings.sparse_model,
            collection_name=settings.evidence_collection_name,
        ),
        point_inspector=build_qdrant_point_inspector(
            settings.qdrant_url,
            qdrant_api_key=settings.qdrant_api_key,
        ),
    )


def create_reconcile_runtime(
    settings: ReconcileAppSettings | None = None,
) -> ReconcileRuntime:
    """Create the remote reconcile runtime with production adapters."""

    resolved_settings = settings or load_reconcile_settings()
    configure_logging(resolved_settings.log_level)
    return build_service_reconcile_runtime(resolved_settings)
