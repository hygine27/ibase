"""Broker task message contracts shared by gateway and job runner."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


SYNC_QDRANT_TASK_NAME = "ibase.job_runner.sync_qdrant_chunk"
SYNC_QDRANT_TASK_QUEUE = "ibase.sync_qdrant"


class SyncTaskDecodeError(ValueError):
    """Raised when one broker payload cannot be decoded."""


@dataclass(frozen=True)
class SyncChunkTaskMessage:
    """Minimal broker message for one projection sync attempt."""

    chunk_id: str


def encode_sync_chunk_task_message(message: SyncChunkTaskMessage) -> dict[str, str]:
    return {"chunk_id": message.chunk_id}


def decode_sync_chunk_task_message(payload: Mapping[str, Any]) -> SyncChunkTaskMessage:
    if not isinstance(payload, Mapping):
        raise SyncTaskDecodeError("sync task payload must be an object")
    chunk_id = payload.get("chunk_id")
    if not isinstance(chunk_id, str):
        raise SyncTaskDecodeError("sync task payload.chunk_id must be a string")
    return SyncChunkTaskMessage(chunk_id=chunk_id)
