"""Pipeline audit domain records shared by service-side workers."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from ibase.contracts.ingest import JsonValue


class PipelineRunStage(StrEnum):
    """Frozen audit stages currently used by the write path."""

    SYNC_QDRANT = "sync_qdrant"
    REEMBED = "reembed"
    REBUILD = "rebuild"


class PipelineRunStatus(StrEnum):
    """Frozen pipeline-run terminal and in-flight states."""

    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class PipelineTriggerSource(StrEnum):
    """Known trigger sources for write-path audit records."""

    GATEWAY_ENQUEUE = "gateway_enqueue"
    RETRY_SWEEP = "retry_sweep"
    TIMEOUT_RECLAIMER = "timeout_reclaimer"
    MANUAL_BATCH = "manual_batch"


@dataclass(frozen=True)
class PipelineRunRecord:
    """One pipeline attempt audit row persisted in PostgreSQL."""

    run_id: str
    stage: PipelineRunStage
    trigger_source: str
    status: PipelineRunStatus
    doc_id: str | None = None
    artifact_id: str | None = None
    extraction_id: str | None = None
    chunk_id: str | None = None
    input_version: str | None = None
    output_version: str | None = None
    job_payload: dict[str, JsonValue] = field(default_factory=dict)
    error_code: str | None = None
    error_message: str | None = None
    queued_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
