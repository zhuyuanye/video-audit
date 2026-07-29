from app.services.evidence_service import EvidenceInput, select_evidence


def test_evidence_candidate_phash_dedup_and_time_diversity():
    frames = [
        EvidenceInput(0, 0.0, "0.jpg", .99, "x", "0000", .9),
        EvidenceInput(1, 0.2, "1.jpg", .98, "x", "0001", .9),
        EvidenceInput(2, 10.0, "2.jpg", .80, "x", "ffff", .9),
        EvidenceInput(3, 20.0, "3.jpg", .70, "other", "aaaa", .9),
    ]
    selected = select_evidence(frames, "x", maximum=3, phash_distance=6)
    assert [frame.frame_index for frame in selected] == [0, 2, 3]
    fallback = select_evidence(frames, None, maximum=3)
    assert len(fallback) == 3
    assert fallback[0].frame_index == 0
    assert select_evidence([EvidenceInput(4, 30.0, "4.jpg", .0)], None)


def test_evidence_normalizes_blur_and_rejects_invalid_clarity():
    selected = select_evidence([EvidenceInput(0, 0, "x", .8, blur_score=30)], None)
    assert selected
    import pytest
    with pytest.raises(ValueError):
        select_evidence([EvidenceInput(0, 0, "x", .8, None, None, 1.1)], None)
