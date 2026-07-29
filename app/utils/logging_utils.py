"""结构化日志配置（structlog）。

日志字段对齐文档 11.1：timestamp/level/service/task_id/video_id/step/duration_ms/error_code/message。
禁止记录 API Key、DB 密码、完整 Base64 图片。
"""
from __future__ import annotations

from typing import Any

import structlog
from structlog.contextvars import bind_contextvars, unbind_contextvars

# 服务名，可被环境覆盖
_SERVICE_NAME = "video-audit"
_SENSITIVE_PARTS = ("password", "secret", "token", "api_key", "authorization", "database_url")

def _sanitize(_, __, event_dict):
    for key in list(event_dict):
        key_lower = key.lower()
        value = event_dict[key]
        if any(part in key_lower for part in _SENSITIVE_PARTS) or "base64" in key_lower:
            event_dict[key] = "[REDACTED]"
        elif isinstance(value, str) and (value.startswith("data:image/") or
                                          (len(value) > 256 and "base64" in value.lower())):
            event_dict[key] = "[REDACTED]"
    return event_dict

def _fixed_service(_, __, event_dict):
    event_dict.pop("service", None)
    event_dict.setdefault("service", _SERVICE_NAME)
    return event_dict

def _message(_, __, event_dict):
    event_dict["message"] = event_dict.pop("event", "")
    return event_dict


def configure_logging(log_level: str = "INFO", service: str = _SERVICE_NAME) -> None:
    """配置 structlog，输出 JSON。

    processor 链：merge_contextvars -> add_log_level -> TimeStamper(iso) -> JSONRenderer。
    """
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            _sanitize,
            _message,
            _fixed_service,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(_parse_level(log_level)),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )
    global _SERVICE_NAME
    _SERVICE_NAME = service
    # 绑定固定的 service 字段
    bind_contextvars(service=service)


def bind_task_context(
    task_id: str | None = None,
    video_id: str | None = None,
    step: str | None = None,
    **extra: Any,
) -> None:
    """绑定任务上下文到 structlog contextvars。"""
    if task_id is not None:
        bind_contextvars(task_id=task_id)
    if video_id is not None:
        bind_contextvars(video_id=video_id)
    if step is not None:
        bind_contextvars(step=step)
    for key, value in extra.items():
        if key != "service":
            bind_contextvars(**{key: value})


def clear_task_context() -> None:
    """清空任务上下文。"""
    unbind_contextvars("task_id", "video_id", "step")


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    """获取绑定好的 logger。"""
    return structlog.get_logger(name)


def _parse_level(level: str) -> int:
    """将字符串日志级别转为 structlog 过滤级别整数。"""
    import logging

    numeric = logging.getLevelName(level.upper())
    if isinstance(numeric, int):
        return numeric
    return logging.INFO
