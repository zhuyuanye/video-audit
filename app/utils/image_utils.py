"""图像处理轻量工具。

本阶段只放纯函数占位（缩放尺寸计算 keep-aspect）。
重逻辑（模糊检测、pHash、压缩）在 Phase 2 补充，届时再延迟导入 cv2/PIL。
本模块顶层不导入 cv2/torch，保证 API 启动链轻量。
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ScaledSize:
    """缩放后的尺寸。"""

    width: int
    height: int


def compute_scaled_size(
    src_width: int,
    src_height: int,
    max_width: int,
) -> ScaledSize:
    """按最大宽度等比缩放（keep-aspect），不放大。

    Args:
        src_width: 原始宽度。
        src_height: 原始高度。
        max_width: 最大宽度。

    Returns:
        缩放后的 ScaledSize。若原始宽度不超过 max_width，则返回原尺寸。
    """
    if src_width <= 0 or src_height <= 0:
        raise ValueError("宽高必须为正数")
    if max_width <= 0:
        raise ValueError("max_width 必须为正数")
    if src_width <= max_width:
        return ScaledSize(width=src_width, height=src_height)
    ratio = max_width / src_width
    new_width = max_width
    new_height = max(1, round(src_height * ratio))
    return ScaledSize(width=new_width, height=new_height)