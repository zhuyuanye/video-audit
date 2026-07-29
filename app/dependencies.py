"""FastAPI 依赖注入：DB 会话、Redis、Settings。"""
from __future__ import annotations

from collections.abc import Generator
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, get_settings

# 模块级懒初始化的引擎与会话工厂（按配置创建一次）
_engine: Any = None
_SessionLocal: Any = None


def _get_engine(database_url: str) -> Any:
    global _engine, _SessionLocal
    if _engine is None or _engine.url.database != database_url.split("/")[-1]:
        _engine = create_engine(database_url, pool_pre_ping=True, connect_args={"connect_timeout": 3}, future=True)
        _SessionLocal = sessionmaker(
            bind=_engine, class_=Session, expire_on_commit=False, future=True
        )
    return _engine


def get_db() -> Generator[Session, None, None]:
    """提供数据库会话，请求结束自动关闭。"""
    settings = get_settings()
    _get_engine(settings.database_url)
    session = _SessionLocal()
    try:
        yield session
    finally:
        session.close()


def get_redis() -> Any:
    """提供 Redis 客户端（延迟导入 redis）。"""
    import redis  # 延迟导入，避免启动链拉起

    settings = get_settings()
    return redis.from_url(settings.redis_url, decode_responses=True, socket_connect_timeout=3, socket_timeout=3)


def get_settings_dep() -> Settings:
    """FastAPI 依赖：返回单例 Settings。"""
    return get_settings()
