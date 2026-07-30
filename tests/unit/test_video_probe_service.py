import json
import subprocess
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.services.video_probe_service import VideoMetadata, VideoProbeError, VideoValidationError, probe_video, validate_video


def payload(video=True):
    return {"format": {"duration": "12.5", "size": "1024", "bit_rate": "800000"}, "streams": ([{"codec_type": "video", "width": 1920, "height": 1080, "codec_name": "h264", "r_frame_rate": "30000/1001"}] if video else [])}


def test_probe_parses_fraction_and_streams():
    result = SimpleNamespace(stdout=json.dumps(payload()), returncode=0)
    with patch("app.services.video_probe_service.subprocess.run", return_value=result) as run:
        metadata = probe_video("input.mp4")
    assert metadata.frame_rate == pytest.approx(30000 / 1001)
    assert metadata.duration == 12.5 and metadata.width == 1920
    assert run.call_args.args[0][:3] == ["ffprobe", "-v", "error"]
    assert run.call_args.kwargs["stdin"] is subprocess.DEVNULL


def test_probe_rejects_no_stream():
    with patch("app.services.video_probe_service.subprocess.run", return_value=SimpleNamespace(stdout=json.dumps(payload(False)))):
        with pytest.raises(VideoProbeError, match="没有媒体流"):
            probe_video("bad.mp4")


def test_probe_timeout_is_domain_error():
    with patch("app.services.video_probe_service.subprocess.run",
               side_effect=subprocess.TimeoutExpired("ffprobe", 30)):
        with pytest.raises(VideoProbeError, match="超时"):
            probe_video("slow.mp4")


def test_validate_limits(clean_settings):
    metadata = VideoMetadata(61, 1920, 1080, "h264", 30, None, 1, 1, 0, False)
    with pytest.raises(VideoValidationError, match="时长"):
        validate_video(metadata, 1, clean_settings)
    metadata = VideoMetadata(10, 4000, 1080, "h264", 30, None, 1, 1, 0, False)
    with pytest.raises(VideoValidationError, match="分辨率"):
        validate_video(metadata, 1, clean_settings)
