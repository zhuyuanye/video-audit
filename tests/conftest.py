"""pytest 全局配置。

提供干净 settings 的 fixture，隔离 .env 与环境变量影响：
清空相关环境变量，并以 _env_file=None 构造 Settings，确保使用代码默认值。
"""
from __future__ import annotations

import pytest

from app.config import Settings, get_settings

# Settings 中所有字段对应的环境变量名（大写）
_SETTINGS_ENV_KEYS: tuple[str, ...] = tuple(
    field.upper() for field in Settings.model_fields
)


@pytest.fixture
def clean_settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    """返回使用代码默认值的 Settings，不受 .env / 环境变量干扰。"""
    for key in _SETTINGS_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    # 别名环境变量也清理
    for alias in ("DATA_DIR", "STORAGE_DATA_DIR", "AUDIO_ASR_MAX_RETRIES", "AUDIO_ASR_MAXIMUM_RETRIES"):
        monkeypatch.delenv(alias, raising=False)
    # 清空 lru_cache，避免返回被污染的旧实例
    get_settings.cache_clear()
    settings = Settings(_env_file=None)
    return settings
