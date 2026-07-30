"""配置默认值断言。

业务参数对齐架构文档；连接地址固定到 Docker 中间件开发拓扑。
"""
from __future__ import annotations

from app.config import Settings
from app.models.audit_task import TASK_PROGRESS, TaskStatus


def test_application_defaults(clean_settings: Settings) -> None:
    assert clean_settings.environment == "development"
    assert clean_settings.log_level == "INFO"


def test_video_limits(clean_settings: Settings) -> None:
    assert clean_settings.video_max_duration_seconds == 60
    assert clean_settings.video_min_duration_seconds == 1
    assert clean_settings.video_max_file_size_mb == 200
    assert clean_settings.video_max_width == 3840
    assert clean_settings.video_max_height == 2160


def test_scene_detection(clean_settings: Settings) -> None:
    assert clean_settings.scene_detection_threshold == 27.0
    assert clean_settings.scene_detection_minimum_scene_length_frames == 15


def test_frames(clean_settings: Settings) -> None:
    assert clean_settings.frames_maximum_image_width == 1280
    assert clean_settings.frames_blur_threshold == 60
    assert clean_settings.frames_phash_distance == 6
    assert clean_settings.frames_maximum_frames == 12
    assert clean_settings.frames_minimum_frames == 3


def test_clip(clean_settings: Settings) -> None:
    assert clean_settings.clip_model_name == "ViT-B-32"
    assert clean_settings.clip_pretrained == "openai"
    assert clean_settings.clip_batch_size == 16
    assert clean_settings.clip_device == "cpu"
    assert clean_settings.clip_normalize is True


def test_milvus(clean_settings: Settings) -> None:
    assert clean_settings.milvus_collection == "risk_frame_embeddings"
    assert clean_settings.milvus_metric_type == "COSINE"
    assert clean_settings.milvus_top_k == 5
    assert clean_settings.milvus_similarity_threshold == 0.85
    assert clean_settings.milvus_strong_match_threshold == 0.95
    assert clean_settings.milvus_uri == "http://localhost:19530"


def test_aggregation(clean_settings: Settings) -> None:
    assert clean_settings.aggregation_minimum_hit_frames == 2
    assert clean_settings.aggregation_qwen_trigger_min_score == 0.75
    assert clean_settings.aggregation_qwen_trigger_max_score == 0.95
    assert clean_settings.aggregation_maximum_evidence_frames == 3


def test_qwen(clean_settings: Settings) -> None:
    assert clean_settings.qwen_enabled is True
    assert clean_settings.qwen_timeout_seconds == 60
    assert clean_settings.qwen_maximum_retries == 3
    assert clean_settings.qwen_maximum_concurrency == 5
    assert clean_settings.qwen_maximum_images == 3
    assert clean_settings.qwen_maximum_output_tokens == 1000
    assert clean_settings.qwen_model == "qwen3-vl-plus"
    assert (
        clean_settings.qwen_base_url
        == "https://dashscope.aliyuncs.com/compatible-mode/v1"
    )
    assert clean_settings.dashscope_api_key == ""
    assert clean_settings.force_qwen_review is False
    assert clean_settings.auto_knowledge_ingest_enabled is True
    assert clean_settings.auto_knowledge_min_confidence == 0.85
    assert clean_settings.auto_knowledge_require_manual_confirmation is False
    assert clean_settings.risk_labels == [
        "夸大宣传",
        "资质缺失",
        "特殊行业前置审查缺失",
        "禁投行业",
        "绝对化用语",
        "功效收益承诺",
        "价格优惠误导",
        "广告可识别性不足",
        "落地页不一致",
        "违背社会良好风尚",
        "无科学事实依据",
        "性感低俗",
        "暴恐",
        "正常",
    ]


def test_ad_review_defaults(clean_settings: Settings) -> None:
    assert clean_settings.ad_review_enabled is True
    assert clean_settings.ad_required is True
    assert "医疗" in clean_settings.ad_sensitive_industries
    assert "电子烟" in clean_settings.ad_prohibited_industries
    assert "保证收益" in clean_settings.ad_claim_promise_terms


def test_risk_labels_support_json_and_csv(monkeypatch) -> None:
    assert Settings(_env_file=None, RISK_LABELS='["自定义", "正常"]').risk_labels == ["自定义", "正常"]
    assert Settings(_env_file=None, RISK_LABELS="自定义,正常").risk_labels == ["自定义", "正常"]


def test_storage(clean_settings: Settings) -> None:
    assert clean_settings.storage_data_dir == "./data"
    assert clean_settings.data_dir == "./data"
    assert clean_settings.storage_upload_retention_days == 3
    assert clean_settings.storage_frame_retention_days == 1
    assert clean_settings.storage_evidence_retention_days == 180


def test_connections(clean_settings: Settings) -> None:
    assert (
        clean_settings.database_url
        == "postgresql+psycopg2://audit:audit@localhost:55432/video_audit"
    )
    assert clean_settings.redis_url == "redis://localhost:56379/0"


def test_task_progress_mapping() -> None:
    """进度映射与文档 5.2.2 一致。"""
    assert TASK_PROGRESS[TaskStatus.pending] == 0
    assert TASK_PROGRESS[TaskStatus.probing] == 10
    assert TASK_PROGRESS[TaskStatus.extracting] == 20
    assert TASK_PROGRESS[TaskStatus.embedding] == 45
    assert TASK_PROGRESS[TaskStatus.searching] == 60
    assert TASK_PROGRESS[TaskStatus.aggregating] == 75
    assert TASK_PROGRESS[TaskStatus.reviewing] == 85
    assert TASK_PROGRESS[TaskStatus.completed] == 100


def test_data_dir_env_override(monkeypatch) -> None:
    """DATA_DIR 环境变量可覆盖 storage_data_dir。"""
    from app.config import get_settings

    get_settings.cache_clear()
    monkeypatch.setenv("DATA_DIR", "/tmp/custom-data")
    settings = Settings(_env_file=None)
    assert settings.storage_data_dir == "/tmp/custom-data"
    get_settings.cache_clear()
