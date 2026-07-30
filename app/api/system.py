"""管理后台系统配置读取接口。"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from app.config import Settings
from app.dependencies import get_settings_dep
from app.schemas.management import (
    AdConfigSnapshot,
    AudioConfigSnapshot,
    FrameConfigSnapshot,
    QwenConfigSnapshot,
    SystemConfigDraftResponse,
    SystemConfigSnapshot,
    SystemHealthItem,
    VectorSearchConfigSnapshot,
    VideoConfigSnapshot,
)

router = APIRouter(prefix="/api/v1/system", tags=["system"])


def _audio_health_item(settings: Settings) -> SystemHealthItem:
    detail = f"{settings.audio_asr_provider} / audio_queue"
    if not settings.audio_review_enabled or settings.audio_asr_provider == "disabled":
        return SystemHealthItem(name="音频审核", detail=detail, state="warn")
    if not settings.dashscope_api_key or settings.dashscope_api_key == "CHANGE_ME_API_KEY":
        return SystemHealthItem(name="音频审核", detail=f"{detail} / missing key", state="failed")
    return SystemHealthItem(name="音频审核", detail=detail, state="ok")


def _ad_health_item(settings: Settings) -> SystemHealthItem:
    detail = "metadata rules / ad_review"
    if not settings.ad_review_enabled:
        return SystemHealthItem(name="广告审核", detail=f"{detail} / disabled", state="warn")
    if settings.ad_required:
        return SystemHealthItem(name="广告审核", detail=f"{detail} / required", state="ok")
    return SystemHealthItem(name="广告审核", detail=f"{detail} / optional", state="warn")


@router.get("/health", response_model=list[SystemHealthItem])
def get_health(settings: Settings = Depends(get_settings_dep)) -> list[SystemHealthItem]:
    """返回管理后台健康卡片；失败组件也用 200 表达，避免前端资源错误。"""
    items = [SystemHealthItem(name="API live", detail="进程存活", state="ok")]
    try:
        from sqlalchemy import text

        from app.dependencies import _get_engine

        engine = _get_engine(settings.database_url)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        items.append(SystemHealthItem(name="PostgreSQL", detail="ready check", state="ok"))
    except Exception:
        items.append(SystemHealthItem(name="PostgreSQL", detail="连接失败", state="failed"))

    try:
        from app.dependencies import get_redis

        redis_client = get_redis()
        if redis_client.ping():
            items.append(SystemHealthItem(name="Redis 队列", detail="audit_queue / audio_queue / qwen_queue", state="ok"))
        else:
            raise RuntimeError("redis ping failed")
    except Exception:
        items.append(SystemHealthItem(name="Redis 队列", detail="连接失败", state="failed"))

    try:
        from pymilvus import MilvusClient

        client = MilvusClient(uri=settings.milvus_uri)
        state = client.get_load_state(collection_name=settings.milvus_collection)
        state_name = str(state.get("state", state)).lower()
        if state_name not in {"loaded", "loadstate.loaded", "3"}:
            raise RuntimeError("collection not loaded")
        items.append(SystemHealthItem(name="Milvus", detail=settings.milvus_collection, state="ok"))
    except Exception:
        items.append(SystemHealthItem(name="Milvus", detail=settings.milvus_collection, state="failed"))

    items.append(SystemHealthItem(name="Qwen-VL", detail="外部 API 不在 ready 中调用", state="warn"))
    items.append(_audio_health_item(settings))
    items.append(_ad_health_item(settings))
    return items


def _draft_path(settings: Settings) -> Path:
    return Path(settings.storage_data_dir) / "config" / "config_draft.json"


def _runtime_config(settings: Settings, health: list[SystemHealthItem] | None = None) -> SystemConfigSnapshot:
    return SystemConfigSnapshot(
        video=VideoConfigSnapshot(
            min_duration_seconds=settings.video_min_duration_seconds,
            max_duration_seconds=settings.video_max_duration_seconds,
            max_file_size_mb=settings.video_max_file_size_mb,
            max_resolution=f"{settings.video_max_width}×{settings.video_max_height}",
            formats=["MP4", "MOV", "AVI", "MKV", "WebM"],
        ),
        frames=FrameConfigSnapshot(
            min=settings.frames_minimum_frames,
            max=settings.frames_maximum_frames,
            blur_threshold=settings.frames_blur_threshold,
            phash_distance=settings.frames_phash_distance,
            max_image_width=settings.frames_maximum_image_width,
        ),
        vector_search=VectorSearchConfigSnapshot(
            collection=settings.milvus_collection,
            top_k=settings.milvus_top_k,
            metric=settings.milvus_metric_type,
            similarity_threshold=settings.milvus_similarity_threshold,
            strong_match_threshold=settings.milvus_strong_match_threshold,
        ),
        qwen=QwenConfigSnapshot(
            enabled=settings.qwen_enabled,
            model=settings.qwen_model,
            prompt_version=settings.qwen_prompt_version,
            trigger_min_score=settings.aggregation_qwen_trigger_min_score,
            trigger_max_score=settings.aggregation_qwen_trigger_max_score,
            timeout_seconds=settings.qwen_timeout_seconds,
            max_retries=settings.qwen_maximum_retries,
            max_concurrency=settings.qwen_maximum_concurrency,
            max_images=settings.qwen_maximum_images,
            force_qwen_review=settings.force_qwen_review,
        ),
        audio=AudioConfigSnapshot(
            enabled=settings.audio_review_enabled,
            required=settings.audio_required,
            asr_provider=settings.audio_asr_provider,
            asr_model=settings.audio_asr_model,
            timeout_seconds=settings.audio_asr_timeout_seconds,
            max_retries=settings.audio_asr_maximum_retries,
            sample_rate=settings.audio_sample_rate,
            channels=settings.audio_channels,
        ),
        ad=AdConfigSnapshot(
            enabled=settings.ad_review_enabled,
            required=settings.ad_required,
            sensitive_industries=settings.ad_sensitive_industries,
            pre_review_industries=settings.ad_pre_review_industries,
            prohibited_industries=settings.ad_prohibited_industries,
            absolute_terms=settings.ad_absolute_terms,
            claim_promise_terms=settings.ad_claim_promise_terms,
            price_misleading_terms=settings.ad_price_misleading_terms,
        ),
        labels=settings.risk_labels,
        health=health
        or [
            SystemHealthItem(name="API live", detail="进程存活", state="ok"),
            SystemHealthItem(name="PostgreSQL", detail="见 /health/ready", state="warn"),
            SystemHealthItem(name="Redis 队列", detail="audit_queue / audio_queue / qwen_queue", state="warn"),
            SystemHealthItem(name="Milvus", detail=settings.milvus_collection, state="warn"),
            SystemHealthItem(name="Qwen-VL", detail="外部 API 不在 ready 中调用", state="warn"),
            _audio_health_item(settings),
            _ad_health_item(settings),
        ],
    )


def _read_draft(settings: Settings) -> SystemConfigSnapshot | None:
    path = _draft_path(settings)
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        saved_at = raw.pop("draft_saved_at", None)
        draft = SystemConfigSnapshot.model_validate(raw)
        return draft.model_copy(
            update={"draft_saved_at": datetime.fromisoformat(saved_at) if saved_at else None}
        )
    except Exception:
        return None


def _validate_draft(payload: SystemConfigSnapshot) -> None:
    if payload.frames.min < 1 or payload.frames.max < payload.frames.min:
        raise HTTPException(422, "frame range is invalid")
    if payload.vector_search.top_k < 1:
        raise HTTPException(422, "top_k must be positive")
    if not 0 <= payload.vector_search.similarity_threshold <= payload.vector_search.strong_match_threshold <= 1:
        raise HTTPException(422, "similarity thresholds are invalid")
    if not 0 <= payload.qwen.trigger_min_score <= payload.qwen.trigger_max_score <= 1:
        raise HTTPException(422, "Qwen trigger interval is invalid")
    if payload.audio.asr_provider not in {"disabled", "qwen_asr"}:
        raise HTTPException(422, "audio ASR provider is invalid")
    if payload.audio.sample_rate < 8000 or payload.audio.channels not in {1, 2}:
        raise HTTPException(422, "audio extraction config is invalid")
    if not payload.ad.prohibited_industries:
        raise HTTPException(422, "ad prohibited industries must not be empty")
    if payload.ad.required and not payload.ad.sensitive_industries:
        raise HTTPException(422, "ad sensitive industries must not be empty when required")
    labels = [label.strip() for label in payload.labels if label.strip()]
    if not labels or "正常" not in labels:
        raise HTTPException(422, "labels must include 正常")


def _to_yaml(value: Any, indent: int = 0) -> str:
    pad = " " * indent
    if isinstance(value, dict):
        lines: list[str] = []
        for key, item in value.items():
            if isinstance(item, (dict, list)):
                lines.append(f"{pad}{key}:")
                lines.append(_to_yaml(item, indent + 2))
            else:
                lines.append(f"{pad}{key}: {json.dumps(item, ensure_ascii=False)}")
        return "\n".join(lines)
    if isinstance(value, list):
        lines = []
        for item in value:
            if isinstance(item, (dict, list)):
                lines.append(f"{pad}-")
                lines.append(_to_yaml(item, indent + 2))
            else:
                lines.append(f"{pad}- {json.dumps(item, ensure_ascii=False)}")
        return "\n".join(lines)
    return f"{pad}{json.dumps(value, ensure_ascii=False)}"


@router.get("/config", response_model=SystemConfigSnapshot)
def get_config(settings: Settings = Depends(get_settings_dep)) -> SystemConfigSnapshot:
    """返回前端配置页需要展示的运行参数。

    该端点只读取配置，不修改运行时参数，也不调用 Qwen-VL。
    """
    runtime = _runtime_config(settings)
    draft = _read_draft(settings)
    if draft is None:
        return runtime
    return draft.model_copy(update={"health": runtime.health})


@router.put("/config/draft", response_model=SystemConfigDraftResponse)
def save_config_draft(
    payload: SystemConfigSnapshot,
    settings: Settings = Depends(get_settings_dep),
) -> SystemConfigDraftResponse:
    _validate_draft(payload)
    saved_at = datetime.now(timezone.utc).replace(tzinfo=None)
    directory = Path(settings.storage_data_dir) / "config"
    directory.mkdir(parents=True, exist_ok=True)
    body = payload.model_dump(mode="json")
    body["draft_saved_at"] = saved_at.isoformat()
    (directory / "config_draft.json").write_text(
        json.dumps(body, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return SystemConfigDraftResponse(ok=True, saved_at=saved_at, message="配置草稿已保存")


@router.get("/config/yaml")
def get_config_yaml(settings: Settings = Depends(get_settings_dep)) -> Response:
    config = _read_draft(settings) or _runtime_config(settings)
    body = _to_yaml(config.model_dump(mode="json", exclude={"health"})) + "\n"
    return Response(content=body, media_type="text/yaml; charset=utf-8")
