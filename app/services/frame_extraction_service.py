"""FFmpeg 抽帧与 JPEG 尺寸规范化。"""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Iterable, Any

from app.utils.file_utils import generate_safe_filename


class FrameExtractionError(RuntimeError):
    pass


def extract_frame(input_path: str | Path, timestamp: float, output_dir: str | Path,
                  max_width: int = 1280) -> Path:
    output = Path(output_dir) / generate_safe_filename("jpg")
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(["ffmpeg", "-nostdin", "-i", str(input_path), "-ss", str(timestamp),
                        "-frames:v", "1", str(output)], check=True, capture_output=True,
                        timeout=30, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as exc:
        output.unlink(missing_ok=True)
        raise FrameExtractionError(f"FFmpeg 抽帧超时: timestamp={timestamp}") from exc
    except (OSError, subprocess.CalledProcessError) as exc:
        output.unlink(missing_ok=True)
        raise FrameExtractionError(f"FFmpeg 抽帧失败: timestamp={timestamp}") from exc
    if not output.is_file() or output.stat().st_size == 0:
        output.unlink(missing_ok=True)
        raise FrameExtractionError("FFmpeg 未生成有效帧文件")
    try:
        from PIL import Image
        with Image.open(output) as image:
            image.load()
            if image.width > max_width:
                height = max(1, round(image.height * max_width / image.width))
                resized = image.convert("RGB").resize((max_width, height), Image.Resampling.LANCZOS)
                resized.save(output, format="JPEG", quality=95)
            elif image.format != "JPEG" or image.mode != "RGB":
                image.convert("RGB").save(output, format="JPEG", quality=95)
    except Exception as exc:
        output.unlink(missing_ok=True)
        raise FrameExtractionError(f"帧图片损坏或无法规范化: {output}") from exc
    return output


def extract_frames(input_path: str | Path, timestamps: Iterable[float], output_dir: str | Path,
                   settings: Any = None) -> list[Path]:
    width = getattr(settings, "frames_maximum_image_width", 1280)
    return [extract_frame(input_path, timestamp, output_dir, width) for timestamp in timestamps]


extract_keyframes = extract_frames
