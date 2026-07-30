from pathlib import Path
import subprocess
from unittest.mock import patch

from PIL import Image
import pytest

from app.services.frame_extraction_service import FrameExtractionError, extract_frame, extract_frames


def test_extract_frame_command_and_resize(tmp_path):
    output = tmp_path / "frame.jpg"
    def run(command, **kwargs):
        Image.new("RGB", (2560, 720), "white").save(command[-1])
    with patch("app.services.frame_extraction_service.generate_safe_filename", return_value="frame.jpg"), patch("app.services.frame_extraction_service.subprocess.run", side_effect=run) as mocked:
        result = extract_frame("video.mp4", 2.5, tmp_path)
    assert result == output
    assert Image.open(result).size == (1280, 360)
    assert mocked.call_args.args[0][:7] == ["ffmpeg", "-nostdin", "-i", "video.mp4", "-ss", "2.5", "-frames:v"]
    assert mocked.call_args.kwargs["stdin"] is subprocess.DEVNULL


def test_extract_frames_batch_and_empty_error(tmp_path):
    with patch("app.services.frame_extraction_service.subprocess.run") as run:
        run.side_effect = lambda command, **kwargs: Path(command[-1]).touch()
        with pytest.raises(FrameExtractionError, match="有效帧"):
            extract_frames("v.mp4", [1, 2], tmp_path)


def test_extract_frame_timeout_is_domain_error(tmp_path):
    with patch("app.services.frame_extraction_service.subprocess.run",
               side_effect=subprocess.TimeoutExpired("ffmpeg", 30)):
        with pytest.raises(FrameExtractionError, match="超时"):
            extract_frame("v.mp4", 1, tmp_path)
