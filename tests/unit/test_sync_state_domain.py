from ibase.domain.sync_state import EVIDENCE_COLLECTION_NAME, build_evidence_identity


def test_build_evidence_identity_uses_frozen_collection_name():
    identity = build_evidence_identity("chunk-001")

    assert identity.collection_name == EVIDENCE_COLLECTION_NAME
    assert identity.point_id == "chunk-001"
    assert identity.chunk_id == "chunk-001"
