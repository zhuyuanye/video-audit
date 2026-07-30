"""文件存储工具：目录初始化、安全文件名、哈希、防路径穿越、磁盘检查。

不依赖 cv2/torch 等重依赖，可在 API 启动链中安全导入。
"""
from __future__ import annotations

import hashlib
import os
import shutil
import uuid
import re
from pathlib import Path

# 数据目录下的子目录（文档 8.1）
SUBDIRS: tuple[str, ...] = (
    "uploads",
    "audio",
    "frames",
    "evidence",
    "knowledge",
    "models",
    "temp",
)


def init_data_dirs(data_dir: str) -> dict[str, Path]:
    """初始化数据根目录及其子目录，返回子目录路径字典。

    Args:
        data_dir: 数据根目录（如 /data/video-audit）。

    Returns:
        {子目录名: Path} 映射。
    """
    root = Path(data_dir)
    root.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    for sub in SUBDIRS:
        p = root / sub
        p.mkdir(parents=True, exist_ok=True)
        paths[sub] = p
    return paths


def get_subdir(data_dir: str, name: str) -> Path:
    """获取指定子目录的路径（不自动创建）。"""
    if name not in SUBDIRS:
        raise ValueError(f"未知子目录: {name}")
    return Path(data_dir) / name


def generate_safe_filename(extension: str = "") -> str:
    """生成 UUID 安全文件名，防止用户文件名作为实际路径。

    Args:
        extension: 扩展名（含或不含前导点均可）。

    Returns:
        如 "abc...def.jpg"。
    """
    name = uuid.uuid4().hex
    if extension:
        ext = extension.lstrip(".")
        if not re.fullmatch(r"[A-Za-z0-9]+", ext):
            raise ValueError("扩展名仅允许字母和数字")
        name = f"{name}.{ext}"
    return name


def safe_join(base: str | Path, *parts: str) -> Path:
    """安全拼接路径，防止路径穿越。

    拼接结果必须落在 base 之下，否则抛出 ValueError。
    """
    base_path = Path(base).resolve()
    target = base_path
    for part in parts:
        # 拒绝绝对路径与包含 .. 的分量
        if os.path.isabs(part) or "\\" in part or ".." in Path(part).parts:
            raise ValueError(f"不安全的路径分量: {part}")
        target = (target / part)
    resolved = target.resolve()
    if not resolved.is_relative_to(base_path):
        raise ValueError(f"路径穿越被拒绝: {resolved} 不在 {base_path} 下")
    return resolved


def compute_sha256(file_path: str | Path, chunk_size: int = 1024 * 1024) -> str:
    """计算文件 SHA-256 哈希。"""
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def disk_free_bytes(path: str | Path) -> int:
    """返回指定路径所在分区的剩余字节数。"""
    return shutil.disk_usage(str(path)).free


def has_enough_space(path: str | Path, required_bytes: int) -> bool:
    """检查磁盘剩余空间是否满足需求。"""
    return disk_free_bytes(path) >= required_bytes
