from __future__ import annotations

import pytest

from ibase.jr import (
    SyncChunkTaskMessage,
    SyncTaskDecodeError,
    decode_sync_chunk_task_message,
    encode_sync_chunk_task_message,
)


def test_sync_chunk_task_message_round_trip_uses_chunk_id_only():
    message = SyncChunkTaskMessage(chunk_id="chunk-001")

    encoded = encode_sync_chunk_task_message(message)
    decoded = decode_sync_chunk_task_message(encoded)

    assert encoded == {"chunk_id": "chunk-001"}
    assert decoded == message


def test_decode_sync_chunk_task_message_rejects_non_string_chunk_id():
    with pytest.raises(SyncTaskDecodeError, match="chunk_id"):
        decode_sync_chunk_task_message({"chunk_id": 1})
