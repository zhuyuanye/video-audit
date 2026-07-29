"""Frame-hit aggregation; scores are risk scores, not probabilities."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

from app.config import Settings, get_settings
from app.services.milvus_service import VectorHit


@dataclass(frozen=True)
class LabelAggregate:
    label: str
    hit_frame_count: int
    hit_count: int
    max_similarity: float
    avg_similarity: float
    hit_frame_ratio: float
    top1_consistency: float
    strong_match_count: int
    score: float
    is_candidate: bool


@dataclass(frozen=True)
class AggregationResult:
    candidates: tuple[LabelAggregate, ...]
    best_candidate: LabelAggregate | None
    total_frame_count: int


def aggregate_hits(
    frame_hits: Mapping[int, Sequence[VectorHit]],
    *,
    total_frame_count: int,
    settings: Settings | None = None,
) -> AggregationResult:
    settings = settings or get_settings()
    if total_frame_count < 1:
        raise ValueError("total_frame_count must be positive and explicitly supplied")
    total = total_frame_count
    by_label: dict[str, list[tuple[int, VectorHit]]] = {}
    for frame_index, hits in frame_hits.items():
        for hit in hits:
            if hit.label:
                by_label.setdefault(hit.label, []).append((frame_index, hit))
    aggregates: list[LabelAggregate] = []
    for label, entries in by_label.items():
        frame_map: dict[int, list[VectorHit]] = {}
        for frame_index, hit in entries:
            frame_map.setdefault(frame_index, []).append(hit)
        frame_count = len(frame_map)
        similarities = [hit.similarity for _, hit in entries]
        max_sim = max(similarities)
        avg_sim = sum(similarities) / len(similarities)
        top1 = sum(1 for hits in frame_hits.values() if hits and
                    max(hits, key=lambda h: h.similarity).label == label)
        strong = sum(1 for sim in similarities if sim >= settings.milvus_strong_match_threshold)
        ratio = frame_count / total
        score = max_sim * 0.5 + avg_sim * 0.3 + ratio * 0.2
        candidate = (
            (frame_count >= settings.aggregation_minimum_hit_frames and
             min(similarities) >= settings.milvus_similarity_threshold)
            or strong >= 1
            or avg_sim >= 0.90
        )
        aggregates.append(LabelAggregate(label, frame_count, len(entries), max_sim, avg_sim,
                                         ratio, top1 / frame_count, strong, score, candidate))
    candidates = tuple(sorted((a for a in aggregates if a.is_candidate), key=lambda a: a.score, reverse=True))
    return AggregationResult(candidates=candidates, best_candidate=candidates[0] if candidates else None,
                             total_frame_count=total_frame_count)
