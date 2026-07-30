"""FFmpeg 音轨提取与标准化。"""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.utils.file_utils import generate_safe_filename


class AudioExtractionError(RuntimeError):
    """音轨提取失败。"""


@dataclass(frozen=True)
class ExtractedAudio:
    path: Path
    duration: float | None
    sample_rate: int
    channels: int
    file_size: int
    format: str = "wav"


def _probe_audio(path: Path) -> tuple[float | None, int]:
    try:
        completed = subprocess.run(
            ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
            stdin=subprocess.DEVNULL,
        )
        payload = json.loads(completed.stdout)
        streams = payload.get("streams") or []
        audio = next((item for item in streams if item.get("codec_type") == "audio"), {})
        duration = payload.get("format", {}).get("duration") or audio.get("duration")
        channels = audio.get("channels")
        return (float(duration) if duration not in (None, "") else None, int(channels or 1))
    except Exception:
        return None, 1


def extract_audio_track(
    input_path: str | Path,
    output_dir: str | Path,
    settings: Any,
) -> ExtractedAudio:
    """提取为 wav/mono/固定采样率，文件名始终为 UUID。"""
    sample_rate = int(getattr(settings, "audio_sample_rate", 16000))
    channels = int(getattr(settings, "audio_channels", 1))
    output = Path(output_dir) / generate_safe_filename("wav")
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-y",
                "-i",
                str(input_path),
                "-vn",
                "-ac",
                str(channels),
                "-ar",
                str(sample_rate),
                "-c:a",
                "pcm_s16le",
                str(output),
            ],
            check=True,
            capture_output=True,
            timeout=60,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired as exc:
        output.unlink(missing_ok=True)
        raise AudioExtractionError("FFmpeg 音轨提取超时") from exc
    except (OSError, subprocess.CalledProcessError) as exc:
        output.unlink(missing_ok=True)
        raise AudioExtractionError("FFmpeg 音轨提取失败") from exc
    if not output.is_file() or output.stat().st_size == 0:
        output.unlink(missing_ok=True)
        raise AudioExtractionError("FFmpeg 未生成有效音频文件")
    duration, probed_channels = _probe_audio(output)
    return ExtractedAudio(
        path=output,
        duration=duration,
        sample_rate=sample_rate,
        channels=probed_channels or channels,
        file_size=output.stat().st_size,
    )
