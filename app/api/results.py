"""结果路由兼容导出；实际结果 API 位于 audit router。"""
from app.api.audit import get_result, evidence

__all__ = ["get_result", "evidence"]
