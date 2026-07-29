from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from app.config import Settings
from app.services.decision_service import decide
from app.services.frame_extraction_service import extract_frames
from app.services.frame_quality_service import assess_frame
from app.services.scene_detection_service import detect_keyframe_times
from app.services.video_probe_service import VideoProbeError, probe_video, validate_video


pytestmark = pytest.mark.e2e


def test_real_preprocessing_chain(generated_video):
    settings = Settings(_env_file=None)
    path = generated_video()
    metadata = probe_video(path)
    assert validate_video(metadata, settings=settings)
    times = detect_keyframe_times(str(path), metadata.duration, settings)
    assert times
    output = path.parent / "frames"
    frames = extract_frames(path, times, output, settings)
    quality = [assess_frame(frame, settings=settings) for frame in frames]
    assert len(frames) == len(quality) and all(frame.exists() for frame in frames)


def test_corrupt_video_fails(generated_video, tmp_path: Path):
    corrupt = tmp_path / "broken.mp4"
    corrupt.write_bytes(b"not a video")
    with pytest.raises(VideoProbeError):
        probe_video(corrupt)


def test_black_video_has_no_valid_frames_and_manual_review(generated_video):
    settings = Settings(_env_file=None)
    path = generated_video("color=c=black:s=96x96:r=12")
    metadata = probe_video(path)
    frames = extract_frames(path, [metadata.duration / 2], path.parent / "black-frames", settings)
    quality = [assess_frame(frame, settings=settings) for frame in frames]
    assert not any(item.valid for item in quality)
    decision = decide(valid_frame_count=0)
    assert decision.decision_source == "manual_review"
    assert decision.need_human_review is True


def test_qwen_external_failure_is_manual_review(monkeypatch):
    from io import BytesIO
    from PIL import Image
    class BrokenClient:
        class chat:
            class completions:
                @staticmethod
                def create(**kwargs):
                    raise RuntimeError("mock provider failure")
    from app.services.qwen_service import QwenReviewFailed, QwenService
    service = QwenService(client=BrokenClient(), redis_client=None,
                          settings=Settings(_env_file=None), sleep=lambda _: None)
    with pytest.raises(QwenReviewFailed):
        image = BytesIO()
        Image.new("RGB", (8, 8), "white").save(image, format="JPEG")
        service.review([image.getvalue()])
    decision = decide(qwen_failed=True, valid_frame_count=1)
    assert decision.decision_source == "manual_review"
    assert decision.need_human_review is True
