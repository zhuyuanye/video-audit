"""场景检测与关键时间点生成。scenedetect 延迟导入。"""
from __future__ import annotations

from typing import Any


def _target(duration: float) -> int:
    if duration <= 10:
        return min(5, max(3, round(3 + max(0, duration - 1) * 2 / 9)))
    if duration <= 30:
        return min(8, max(5, round(5 + (duration - 10) * 3 / 20)))
    return min(12, max(8, round(8 + (duration - 30) * 4 / 30)))


def _uniform(duration: float, count: int) -> list[float]:
    if count <= 0 or duration <= 0:
        return []
    return [duration * i / (count + 1) for i in range(1, count + 1)]


def _spread(points: list[float], duration: float, count: int) -> list[float]:
    """从场景中点中均匀选点，避免超量时永远保留视频开头。"""
    if len(points) <= count:
        return points
    selected: list[float] = []
    for target in _uniform(duration, count):
        candidate = min(points, key=lambda point: (abs(point - target), point))
        if candidate not in selected:
            selected.append(candidate)
    # 极近场景可能命中同一点；用剩余点补齐，并再次按时间排序。
    for point in points:
        if len(selected) >= count:
            break
        if point not in selected:
            selected.append(point)
    return sorted(selected)


def detect_keyframe_times(path: str, duration: float, settings: Any = None) -> list[float]:
    from scenedetect import ContentDetector, detect
    threshold = getattr(settings, "scene_detection_threshold", 27.0)
    min_len = getattr(settings, "scene_detection_minimum_scene_length_frames", 15)
    scenes = detect(path, ContentDetector(threshold=threshold, min_scene_len=min_len))
    points = [(scene[0].get_seconds() + scene[1].get_seconds()) / 2 for scene in scenes]
    target = _target(duration)
    points = sorted({round(p, 6) for p in points if 0 < p < duration})
    maximum = min(12, getattr(settings, "frames_maximum_frames", 12))
    target = min(target, maximum)
    points = _spread(points, duration, target)
    for point in _uniform(duration, max(0, target - len(points))):
        if all(abs(point - old) > 1e-6 for old in points):
            points.append(point)
    return sorted({round(p, 6) for p in points})[:maximum]


detect_scenes = detect_keyframe_times
