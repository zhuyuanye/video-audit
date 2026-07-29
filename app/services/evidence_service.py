"""Evidence-frame ranking and perceptual deduplication."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class EvidenceInput:
    frame_index: int
    timestamp: float
    image_path: str
    similarity: float
    label: str | None = None
    phash: str | None = None
    clarity: float = 1.0
    blur_score: float | None = None
    source_id: str | None = None
    reason: str | None = None
    is_valid: bool = True


@dataclass(frozen=True)
class EvidenceFrame:
    frame_index: int
    timestamp: float
    image_path: str
    similarity: float
    score: float
    label: str | None
    source_id: str | None
    reason: str | None


def _phash_distance(left: str | None, right: str | None) -> int | None:
    if not left or not right:
        return None
    try:
        return (int(left, 16) ^ int(right, 16)).bit_count()
    except ValueError:
        return None


def select_evidence(
    frames: Sequence[EvidenceInput],
    candidate_label: str | None = None,
    maximum: int = 3,
    phash_distance: int = 6,
) -> list[EvidenceFrame]:
    if not 1 <= maximum <= 3:
        raise ValueError("maximum evidence frames must be between 1 and 3")
    if phash_distance < 0:
        raise ValueError("phash_distance must be non-negative")
    valid_frames = [frame for frame in frames if frame.is_valid]
    for frame in valid_frames:
        if not 0.0 <= frame.clarity <= 1.0:
            raise ValueError("clarity must be normalized to [0, 1]")
        if frame.blur_score is not None and frame.blur_score < 0:
            raise ValueError("blur_score must be non-negative")
    if not valid_frames:
        return []
    # Candidate frames are preferred, not required: force-Qwen and sparse
    # retrieval still need up to three valid evidence frames.
    if candidate_label:
        pool = sorted(valid_frames, key=lambda frame: frame.label != candidate_label)
    else:
        pool = list(valid_frames)
    selected: list[EvidenceFrame] = []
    selected_inputs: list[EvidenceInput] = []
    while pool and len(selected) < maximum:
        viable = []
        for frame in pool:
            distances = [_phash_distance(frame.phash, item.phash) for item in selected_inputs]
            if any(distance is not None and distance <= phash_distance for distance in distances):
                continue
            time_diversity = 1.0 if not selected else min(
                abs(frame.timestamp - item.timestamp) for item in selected
            ) / (1.0 + max(abs(frame.timestamp - item.timestamp) for item in selected))
            label_consistency = 1.0 if not candidate_label or frame.label == candidate_label else 0.0
            clarity = frame.clarity if frame.blur_score is None else min(frame.blur_score / 60.0, 1.0)
            score = frame.similarity * 0.6 + label_consistency * 0.2 + clarity * 0.1 + time_diversity * 0.1
            viable.append((score, frame))
        if not viable:
            break
        score, winner = max(
            viable,
            key=lambda item: (item[0], bool(item[1].source_id and item[1].reason),
                              item[1].similarity, -item[1].frame_index),
        )
        selected.append(EvidenceFrame(winner.frame_index, winner.timestamp, winner.image_path,
                                      winner.similarity, score, winner.label, winner.source_id, winner.reason))
        selected_inputs.append(winner)
        pool.remove(winner)
    return selected
