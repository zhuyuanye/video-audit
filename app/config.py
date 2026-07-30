"""应用配置。

业务参数默认值取自架构设计文档 9.2 节；本地连接地址固定到 Docker 中间件端口。
采用 pydantic-settings 扁平结构：每个字段对应一个环境变量（大写形式），
连接与密钥类字段使用文档约定的环境变量名。
"""
from __future__ import annotations

from functools import lru_cache

from typing import Annotated

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """全局配置。"""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ---- 应用 ----
    environment: str = Field(default="development")
    log_level: str = Field(default="INFO")

    # ---- 数据库 / 缓存 / 向量库 ----
    database_url: str = Field(
        default="postgresql+psycopg2://audit:audit@localhost:55432/video_audit"
    )
    redis_url: str = Field(default="redis://localhost:56379/0")
    milvus_uri: str = Field(default="http://localhost:19530")

    # ---- 视频限制 ----
    video_max_duration_seconds: int = Field(default=60)
    video_min_duration_seconds: int = Field(default=1)
    video_max_file_size_mb: int = Field(default=200)
    video_max_width: int = Field(default=3840)
    video_max_height: int = Field(default=2160)

    # ---- 场景检测 ----
    scene_detection_threshold: float = Field(default=27.0)
    scene_detection_minimum_scene_length_frames: int = Field(default=15)

    # ---- 帧处理 ----
    frames_maximum_image_width: int = Field(default=1280)
    frames_blur_threshold: float = Field(default=60.0)
    frames_phash_distance: int = Field(default=6)
    frames_maximum_frames: int = Field(default=12)
    frames_minimum_frames: int = Field(default=3)

    # ---- CLIP ----
    clip_model_name: str = Field(default="ViT-B-32")
    clip_pretrained: str = Field(default="openai")
    clip_batch_size: int = Field(default=16)
    clip_device: str = Field(default="cpu")
    clip_normalize: bool = Field(default=True)
    application_version: str = Field(default="mvp-v1")
    clip_model_version: str = Field(
        default="ViT-B-32/openai:preprocess-v1:dim512:application_version=mvp-v1"
    )

    # ---- Milvus 检索 ----
    milvus_collection: str = Field(default="risk_frame_embeddings")
    milvus_metric_type: str = Field(default="COSINE")
    milvus_top_k: int = Field(default=5)
    milvus_similarity_threshold: float = Field(default=0.85)
    milvus_strong_match_threshold: float = Field(default=0.95)

    # ---- 聚合 ----
    aggregation_minimum_hit_frames: int = Field(default=2)
    aggregation_qwen_trigger_min_score: float = Field(default=0.75)
    aggregation_qwen_trigger_max_score: float = Field(default=0.95)
    aggregation_maximum_evidence_frames: int = Field(default=3)

    # ---- Qwen-VL ----
    qwen_enabled: bool = Field(default=True)
    qwen_timeout_seconds: int = Field(default=60)
    qwen_maximum_retries: int = Field(default=3, validation_alias=AliasChoices("QWEN_MAX_RETRIES", "QWEN_MAXIMUM_RETRIES"))
    qwen_maximum_concurrency: int = Field(default=5, validation_alias=AliasChoices("QWEN_MAX_CONCURRENCY", "QWEN_MAXIMUM_CONCURRENCY"))
    qwen_maximum_images: int = Field(default=3, validation_alias=AliasChoices("QWEN_MAX_IMAGES", "QWEN_MAXIMUM_IMAGES"))
    qwen_maximum_output_tokens: int = Field(default=1000, validation_alias=AliasChoices("QWEN_MAX_OUTPUT_TOKENS", "QWEN_MAXIMUM_OUTPUT_TOKENS"))
    dashscope_api_key: str = Field(default="")
    qwen_base_url: str = Field(
        default="https://dashscope.aliyuncs.com/compatible-mode/v1"
    )
    qwen_model: str = Field(default="qwen3-vl-plus")
    qwen_prompt_version: str = Field(default="risk-review-v1")
    force_qwen_review: bool = Field(default=False)
    auto_knowledge_ingest_enabled: bool = Field(default=True)
    auto_knowledge_min_confidence: float = Field(default=0.85)
    auto_knowledge_require_manual_confirmation: bool = Field(default=False)

    # ---- 音频审核 ----
    audio_review_enabled: bool = Field(default=True)
    audio_required: bool = Field(default=True)
    audio_asr_provider: str = Field(default="qwen_asr")
    audio_asr_model: str = Field(default="qwen3-asr-flash")
    audio_asr_base_url: str = Field(default="")
    audio_asr_timeout_seconds: int = Field(default=60)
    audio_asr_maximum_retries: int = Field(
        default=3,
        validation_alias=AliasChoices("AUDIO_ASR_MAX_RETRIES", "AUDIO_ASR_MAXIMUM_RETRIES"),
    )
    audio_sample_rate: int = Field(default=16000)
    audio_channels: int = Field(default=1)
    audio_maximum_bytes: int = Field(default=15 * 1024 * 1024)
    audio_prompt_version: str = Field(default="audio-risk-v1")
    audio_risk_keywords: Annotated[dict[str, list[str]], NoDecode] = Field(
        default={
            "夸大宣传": ["包治", "根治", "百分百有效", "稳赚", "保证收益"],
            "违背社会良好风尚": ["歧视", "羞辱", "拜金", "嫌贫爱富"],
            "无科学事实依据": ["偏方", "神药", "排毒治百病", "没有副作用"],
            "性感低俗": ["裸聊", "约炮", "成人视频", "低俗诱导"],
            "暴恐": ["炸弹", "恐怖袭击", "杀人", "血腥"],
        },
        validation_alias=AliasChoices("AUDIO_RISK_KEYWORDS", "audio_risk_keywords"),
    )

    # ---- 广告投放审核 ----
    ad_review_enabled: bool = Field(default=True)
    ad_required: bool = Field(default=True)
    ad_sensitive_industries: Annotated[list[str], NoDecode] = Field(
        default=["医疗", "药品", "医疗器械", "保健食品", "特殊医学用途配方食品", "金融", "教育培训", "房地产", "招商加盟", "酒类", "化妆品"],
        validation_alias=AliasChoices("AD_SENSITIVE_INDUSTRIES", "ad_sensitive_industries"),
    )
    ad_pre_review_industries: Annotated[list[str], NoDecode] = Field(
        default=["医疗", "药品", "医疗器械", "保健食品", "特殊医学用途配方食品"],
        validation_alias=AliasChoices("AD_PRE_REVIEW_INDUSTRIES", "ad_pre_review_industries"),
    )
    ad_prohibited_industries: Annotated[list[str], NoDecode] = Field(
        default=["烟草", "电子烟"],
        validation_alias=AliasChoices("AD_PROHIBITED_INDUSTRIES", "ad_prohibited_industries"),
    )
    ad_absolute_terms: Annotated[list[str], NoDecode] = Field(
        default=["国家级", "最高级", "最佳", "全网第一", "第一品牌", "最低价", "永久", "绝对", "百分百", "100%"],
        validation_alias=AliasChoices("AD_ABSOLUTE_TERMS", "ad_absolute_terms"),
    )
    ad_claim_promise_terms: Annotated[list[str], NoDecode] = Field(
        default=["包治", "根治", "保证收益", "稳赚", "必赚", "零风险", "无风险", "包过", "没有副作用"],
        validation_alias=AliasChoices("AD_CLAIM_PROMISE_TERMS", "ad_claim_promise_terms"),
    )
    ad_price_misleading_terms: Annotated[list[str], NoDecode] = Field(
        default=["全网最低", "史低", "0元购", "免费领取", "限时免费", "买一送十"],
        validation_alias=AliasChoices("AD_PRICE_MISLEADING_TERMS", "ad_price_misleading_terms"),
    )
    # JSON 数组和逗号分隔字符串均支持；“正常”是合法的非风险结论。
    risk_labels: Annotated[list[str], NoDecode] = Field(
        default=[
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
        ],
        validation_alias=AliasChoices("RISK_LABELS", "risk_labels"),
    )

    @field_validator("risk_labels", mode="before")
    @classmethod
    def parse_risk_labels(cls, value: object) -> list[str]:
        import json

        if isinstance(value, str):
            try:
                parsed = json.loads(value)
            except json.JSONDecodeError:
                parsed = [item.strip() for item in value.split(",") if item.strip()]
            value = parsed
        if not isinstance(value, list) or not value or any(
            type(item) is not str or not item.strip() for item in value
        ):
            raise ValueError("RISK_LABELS must be a non-empty list of strings")
        return list(dict.fromkeys(item.strip() for item in value))

    @field_validator(
        "ad_sensitive_industries",
        "ad_pre_review_industries",
        "ad_prohibited_industries",
        "ad_absolute_terms",
        "ad_claim_promise_terms",
        "ad_price_misleading_terms",
        mode="before",
    )
    @classmethod
    def parse_string_list(cls, value: object) -> list[str]:
        import json

        if isinstance(value, str):
            try:
                parsed = json.loads(value)
            except json.JSONDecodeError:
                parsed = [item.strip() for item in value.split(",") if item.strip()]
            value = parsed
        if not isinstance(value, list):
            raise ValueError("value must be a list of strings")
        return list(dict.fromkeys(str(item).strip() for item in value if str(item).strip()))

    @field_validator("audio_asr_provider")
    @classmethod
    def validate_audio_asr_provider(cls, value: str) -> str:
        provider = value.strip().lower()
        if provider not in {"disabled", "qwen_asr"}:
            raise ValueError("AUDIO_ASR_PROVIDER must be disabled or qwen_asr")
        return provider

    @field_validator("audio_risk_keywords", mode="before")
    @classmethod
    def parse_audio_risk_keywords(cls, value: object) -> dict[str, list[str]]:
        import json

        if isinstance(value, str):
            value = json.loads(value)
        if not isinstance(value, dict):
            raise ValueError("AUDIO_RISK_KEYWORDS must be a JSON object")
        parsed: dict[str, list[str]] = {}
        for label, keywords in value.items():
            if not isinstance(label, str) or not label.strip():
                raise ValueError("audio keyword labels must be non-empty strings")
            if isinstance(keywords, str):
                items = [item.strip() for item in keywords.split(",") if item.strip()]
            elif isinstance(keywords, list):
                items = [str(item).strip() for item in keywords if str(item).strip()]
            else:
                raise ValueError("audio keyword values must be string lists")
            if items:
                parsed[label.strip()] = list(dict.fromkeys(items))
        return parsed

    @property
    def allowed_risk_labels(self) -> frozenset[str]:
        return frozenset(self.risk_labels)

    @property
    def qwen_max_retries(self) -> int:
        return self.qwen_maximum_retries

    @property
    def qwen_max_concurrency(self) -> int:
        return self.qwen_maximum_concurrency

    @property
    def audio_asr_retries(self) -> int:
        return self.audio_asr_maximum_retries

    @property
    def resolved_audio_asr_base_url(self) -> str:
        return self.audio_asr_base_url or self.qwen_base_url

    # ---- 文件存储 ----
    # DATA_DIR 与 STORAGE_DATA_DIR 均可覆盖
    storage_data_dir: str = Field(
        default="./data",
        validation_alias=AliasChoices("DATA_DIR", "STORAGE_DATA_DIR"),
    )
    storage_upload_retention_days: int = Field(default=3)
    storage_frame_retention_days: int = Field(default=1)
    storage_evidence_retention_days: int = Field(default=180)

    @property
    def data_dir(self) -> str:
        """数据根目录（storage_data_dir 的便捷别名）。"""
        return self.storage_data_dir


@lru_cache
def get_settings() -> Settings:
    """返回单例 Settings。"""
    return Settings()
