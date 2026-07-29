"""关键帧质量过滤、pHash 去重及不足补偿的纯逻辑辅助。重依赖延迟导入。"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Any


@dataclass(frozen=True)
class FrameQualityResult:
    valid: bool
    reason: str | None = None
    blur_score: float | None = None
    phash: str | None = None
    width: int = 0
    height: int = 0


@dataclass(frozen=True)
class CompensationResult:
    """第二批抽帧计划；不足状态须由二批过滤完成后计算。"""
    times: tuple[float, ...]
    insufficient_frames: bool = False

    def __iter__(self):
        # 保持旧调用方对 (times, insufficient) 的解包兼容。
        yield list(self.times)
        yield self.insufficient_frames


def assess_frame(path: str | Path, existing_phashes: Iterable[Any] = (), settings: Any = None) -> FrameQualityResult:
    from PIL import UnidentifiedImageError
    try:
        from PIL import Image
        import cv2
        import numpy as np
        import imagehash
        with Image.open(path) as image:
            image.load()
            width, height = image.size
            if width <= 0 or height <= 0:
                return FrameQualityResult(False, "invalid_dimensions", width=width, height=height)
            gray = np.asarray(image.convert("L"))
            black_ratio = float((gray <= 10).mean())
            if float(gray.mean()) <= 10 or black_ratio >= 0.90:
                return FrameQualityResult(False, "black_frame", width=width, height=height)
            blur = float(cv2.Laplacian(gray, cv2.CV_64F).var())
            threshold = getattr(settings, "frames_blur_threshold", 60.0)
            digest = imagehash.phash(image)
            def distance(old: Any) -> int:
                if isinstance(old, str):
                    old = imagehash.hex_to_hash(old)
                return digest - old
            if any(distance(old) <= getattr(settings, "frames_phash_distance", 6) for old in existing_phashes):
                return FrameQualityResult(False, "duplicate_frame", blur, str(digest), width, height)
            if blur < threshold:
                return FrameQualityResult(False, "blurry_frame", blur, str(digest), width, height)
            return FrameQualityResult(True, None, blur, str(digest), width, height)
    except (FileNotFoundError, UnidentifiedImageError, OSError, ValueError) as exc:
        return FrameQualityResult(False, "corrupt_frame")


def remove_invalid_frame(path: str | Path, result: FrameQualityResult) -> None:
    if not result.valid:
        Path(path).unlink(missing_ok=True)


def compensation_times(duration: float, used_times: Iterable[float], minimum_frames: int,
                        maximum_frames: int = 12) -> list[float]:
    """按有效帧数缺口生成第二批时间点；used_times 仅用于排除。"""
    used = {round(x, 6) for x in used_times}
    # 该函数本身不知道有效帧数，调用方通过 compensate_frames 传入缺口。
    return [x for x in _candidate_times(duration, maximum_frames) if x not in used]


def _candidate_times(duration: float, count: int) -> list[float]:
    if duration <= 0 or count <= 0:
        return []
    return [round(duration * i / (count + 1), 6) for i in range(1, count + 1)]


def compensate_frames(duration: float, valid_count: int, minimum_frames: int = 3,
                      maximum_frames: int = 12, used_times: Iterable[float] = ()) -> CompensationResult:
    need = max(0, minimum_frames - valid_count)
    used = {round(x, 6) for x in used_times}
    # 先生成足够密的候选点，used_times 的数量不能代替 valid_count。
    candidate_count = max(maximum_frames, minimum_frames + len(used) + 1)
    points = [x for x in _candidate_times(duration, candidate_count) if x not in used][:need]
    return CompensationResult(tuple(points))


def insufficient_after_quality_filter(valid_count: int, minimum_frames: int) -> bool:
    """二批抽取并过滤完成后调用，唯一负责产生 insufficient_frames。"""
    return valid_count < minimum_frames


generate_compensation_times = compensation_times
filter_frame = assess_frame
