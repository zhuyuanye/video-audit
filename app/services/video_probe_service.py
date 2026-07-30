"""视频元数据解析与校验（ffprobe）。本模块不在导入时加载媒体处理库。"""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any


class VideoProbeError(RuntimeError):
    """视频无法解析或不满足审核输入契约。"""


class VideoValidationError(ValueError):
    """视频元数据越过输入限制。"""


@dataclass(frozen=True)
class VideoMetadata:
    duration: float
    width: int
    height: int
    codec: str
    frame_rate: float
    bit_rate: int | None
    file_size: int
    video_stream_count: int
    audio_stream_count: int
    has_audio: bool


def _rate(value: Any) -> float:
    if value in (None, "", "0/0"):
        return 0.0
    try:
        return float(Fraction(str(value)))
    except (ValueError, ZeroDivisionError):
        raise VideoProbeError(f"无法解析帧率: {value!r}") from None


def probe_video(path: str | Path) -> VideoMetadata:
    """调用 ffprobe 并从 JSON 中提取视频/音频元数据。"""
    try:
        completed = subprocess.run(
            ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
            check=True, capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired as exc:
        raise VideoProbeError(f"ffprobe 解析超时: {path}") from exc
    except (OSError, subprocess.CalledProcessError) as exc:
        raise VideoProbeError(f"ffprobe 解析失败: {path}") from exc
    try:
        payload = json.loads(completed.stdout)
        streams = payload.get("streams")
        if not isinstance(streams, list) or not streams:
            raise VideoProbeError("视频没有媒体流")
        videos = [s for s in streams if s.get("codec_type") == "video"]
        audios = [s for s in streams if s.get("codec_type") == "audio"]
        if not videos:
            raise VideoProbeError("视频没有视频流")
        stream = videos[0]
        fmt = payload.get("format") or {}
        duration = float(fmt.get("duration", stream.get("duration", 0)))
        width, height = int(stream.get("width", 0)), int(stream.get("height", 0))
        size = int(float(fmt.get("size", 0)))
        bitrate = fmt.get("bit_rate", stream.get("bit_rate"))
        return VideoMetadata(duration, width, height, str(stream.get("codec_name") or ""),
                             _rate(stream.get("r_frame_rate") or stream.get("avg_frame_rate")),
                             int(float(bitrate)) if bitrate not in (None, "") else None, size,
                             len(videos), len(audios), bool(audios))
    except VideoProbeError:
        raise
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise VideoProbeError(f"ffprobe 输出无效: {path}") from exc


parse_video_metadata = probe_video


def validate_video(metadata: VideoMetadata, file_size: int | None = None, settings: Any = None) -> bool:
    """严格校验视频限制；成功返回 None，失败抛出带原因的领域错误。"""
    minimum = getattr(settings, "video_min_duration_seconds", 1)
    maximum = getattr(settings, "video_max_duration_seconds", 60)
    max_mb = getattr(settings, "video_max_file_size_mb", 200)
    max_width = getattr(settings, "video_max_width", 3840)
    max_height = getattr(settings, "video_max_height", 2160)
    actual_size = metadata.file_size if file_size is None else file_size
    if metadata.duration <= 0 or metadata.duration < minimum or metadata.duration > maximum:
        raise VideoValidationError(f"视频时长必须在 {minimum}–{maximum} 秒内，实际 {metadata.duration:g} 秒")
    if actual_size < 0 or actual_size > max_mb * 1024 * 1024:
        raise VideoValidationError(f"视频文件不得超过 {max_mb}MB，实际 {actual_size} bytes")
    if metadata.width <= 0 or metadata.height <= 0 or metadata.width > max_width or metadata.height > max_height:
        raise VideoValidationError(f"视频分辨率不得超过 {max_width}×{max_height}")
    if metadata.video_stream_count < 1:
        raise VideoValidationError("视频至少需要一个视频流")
    return True
