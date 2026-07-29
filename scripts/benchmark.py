"""Repeatable media-preprocessing benchmark (AI is opt-in)."""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings


def run_benchmark(video: str | Path, *, settings: Any = None) -> dict[str, Any]:
    settings = settings or get_settings()
    timings: dict[str, float] = {}
    started = time.perf_counter()
    from app.services.video_probe_service import probe_video, validate_video
    metadata = probe_video(video)
    validate_video(metadata, settings=settings)
    timings["probe_ms"] = (time.perf_counter() - started) * 1000
    started = time.perf_counter()
    from app.services.scene_detection_service import detect_keyframe_times
    times = detect_keyframe_times(str(video), metadata.duration, settings)
    timings["scene_ms"] = (time.perf_counter() - started) * 1000
    with tempfile.TemporaryDirectory(prefix="video-audit-benchmark-") as directory:
        started = time.perf_counter()
        from app.services.frame_extraction_service import extract_frames
        paths = extract_frames(str(video), times, directory, settings)
        timings["extract_ms"] = (time.perf_counter() - started) * 1000
        started = time.perf_counter()
        from app.services.frame_quality_service import assess_frame
        quality = [assess_frame(path, settings=settings) for path in paths]
        timings["quality_ms"] = (time.perf_counter() - started) * 1000
    result = {"video_seconds": metadata.duration, "planned_frames": len(times),
              "extracted_frames": len(paths), "valid_frames": sum(item.valid for item in quality),
              "timings_ms": timings}
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="视频预处理基准")
    parser.add_argument("video")
    args = parser.parse_args(argv)
    try:
        print(json.dumps(run_benchmark(args.video), ensure_ascii=False))
        return 0
    except Exception:
        print(json.dumps({"error": "benchmark_failed"}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
