"""Helpers for pipeline attempt audit records."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from ibase.contracts.ingest import JsonValue
from ibase.domain import (
    PipelineRunRecord,
    PipelineRunStage,
    PipelineRunStatus,
    PipelineTriggerSource,
)


def _as_trigger_source(value: PipelineTriggerSource | str) -> str:
    return value.value if isinstance(value, PipelineTriggerSource) else value


def build_running_pipeline_run(
    *,
    run_id: str,
    stage: PipelineRunStage,
    trigger_source: PipelineTriggerSource | str,
    started_at: datetime,
    chunk_id: str | None = None,
    doc_id: str | None = None,
    artifact_id: str | None = None,
    extraction_id: str | None = None,
    input_version: str | None = None,
    job_payload: dict[str, JsonValue] | None = None,
) -> PipelineRunRecord:
    return PipelineRunRecord(
        run_id=run_id,
        stage=stage,
        trigger_source=_as_trigger_source(trigger_source),
        status=PipelineRunStatus.RUNNING,
        doc_id=doc_id,
        artifact_id=artifact_id,
        extraction_id=extraction_id,
        chunk_id=chunk_id,
        input_version=input_version,
        job_payload=dict(job_payload or {}),
        started_at=started_at,
    )


def build_succeeded_pipeline_run(
    record: PipelineRunRecord,
    *,
    finished_at: datetime,
    output_version: str | None,
) -> PipelineRunRecord:
    return replace(
        record,
        status=PipelineRunStatus.SUCCEEDED,
        output_version=output_version,
        error_code=None,
        error_message=None,
        finished_at=finished_at,
    )


def build_failed_pipeline_run(
    record: PipelineRunRecord,
    *,
    finished_at: datetime,
    error_code: str,
    error_message: str | None,
) -> PipelineRunRecord:
    return replace(
        record,
        status=PipelineRunStatus.FAILED,
        error_code=error_code,
        error_message=error_message,
        finished_at=finished_at,
    )
