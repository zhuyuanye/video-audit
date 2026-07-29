"""通用指数退避重试辅助。

供后续服务层使用。本阶段只提供工具函数，不引入业务依赖。
"""
from __future__ import annotations

import time
from collections.abc import Callable
from functools import wraps
from typing import Any, TypeVar

T = TypeVar("T")


def with_retry(
    func: Callable[..., T],
    *,
    max_attempts: int = 3,
    base_delay: float = 1.0,
    retryable_exceptions: tuple[type[BaseException], ...] = (Exception,),
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """同步执行 func，失败时指数退避重试。

    Args:
        func: 要执行的函数。
        max_attempts: 最大尝试次数（含首次）。
        base_delay: 首次重试基础延迟（秒），每次乘 2^(attempt-1)。
        retryable_exceptions: 触发重试的异常类型。
        sleep: 可替换的 sleep 函数（便于测试）。

    Returns:
        func 的返回值。

    Raises:
        最后一次失败时抛出原始异常。
    """
    last_exc: BaseException | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            return func()
        except retryable_exceptions as exc:  # noqa: BLE001
            last_exc = exc
            if attempt >= max_attempts:
                break
            delay = base_delay * (2 ** (attempt - 1))
            sleep(delay)
    assert last_exc is not None
    raise last_exc


def retry(
    *,
    max_attempts: int = 3,
    base_delay: float = 1.0,
    retryable_exceptions: tuple[type[BaseException], ...] = (Exception,),
    sleep: Callable[[float], None] = time.sleep,
) -> Callable[[Callable[..., T]], Callable[..., T]]:
    """装饰器形式的指数退避重试。"""

    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> T:
            return with_retry(
                lambda: func(*args, **kwargs),
                max_attempts=max_attempts,
                base_delay=base_delay,
                retryable_exceptions=retryable_exceptions,
                sleep=sleep,
            )

        return wrapper

    return decorator