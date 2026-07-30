"""Qwen-VL lane：图片编码、并发限制、调用重试和输出校验。"""
from __future__ import annotations

import base64
import io
import json
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Iterable

from app.config import Settings, get_settings
from app.schemas.qwen import QwenReviewResult

try:  # 延迟导入仍允许单测在没有 SDK 时注入 client
    from openai import OpenAI
except ImportError:  # pragma: no cover
    OpenAI = None  # type: ignore[assignment,misc]


class QwenReviewFailed(RuntimeError):
    """Qwen 连续失败；上层必须转 manual_review。"""


class QwenConcurrencyUnavailable(QwenReviewFailed):
    """Redis 信号量在等待窗口内没有可用 permit。"""


class RedisConcurrencyGuard:
    """基于 Redis ZSET lease 的跨进程 Qwen 并发 guard。"""

    ACQUIRE_SCRIPT = """
local now = tonumber(ARGV[1])
local limit = tonumber(ARGV[2])
local token = ARGV[3]
local expiry = tonumber(ARGV[4])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now)
if redis.call('ZCARD', KEYS[1]) < limit then
  redis.call('ZADD', KEYS[1], expiry, token)
  return 1
end
return 0
"""
    RELEASE_SCRIPT = """
return redis.call('ZREM', KEYS[1], ARGV[1])
"""

    def __init__(
        self, redis_client: Any, limit: int, key: str = "qwen:concurrency",
        lease_ttl: float = 60.0,
    ) -> None:
        self.redis = redis_client
        self.limit = limit
        self.key = key
        self.lease_ttl = lease_ttl
        self.token: str | None = None

    def acquire(self, timeout: float = 5.0, poll_interval: float = 0.05) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            token = uuid.uuid4().hex
            now = time.time()
            expiry = now + self.lease_ttl
            acquired = self.redis.eval(
                self.ACQUIRE_SCRIPT, 1, self.key, now, self.limit, token, expiry
            )
            if int(acquired) == 1:
                self.token = token
                return True
            time.sleep(poll_interval)
        return False

    def release(self) -> None:
        if self.token is not None:
            try:
                self.redis.eval(self.RELEASE_SCRIPT, 1, self.key, self.token)
            finally:
                self.token = None

    def __enter__(self) -> "RedisConcurrencyGuard":
        if not self.acquire():
            raise QwenConcurrencyUnavailable("Qwen concurrency permit unavailable")
        return self

    def __exit__(self, *_: Any) -> None:
        self.release()


# 便于不同 Worker 实现按“信号量”术语注入。
RedisSemaphore = RedisConcurrencyGuard


def should_call_qwen(
    risk_score: float,
    multi_frame_consistent: bool,
    has_valid_frames: bool,
    force: bool,
    has_knowledge_hit: bool = True,
) -> bool:
    if not has_valid_frames:
        return False
    if force:
        return True
    if not has_knowledge_hit:
        return True
    if risk_score < 0.75:
        return False
    if risk_score > 0.95 and multi_frame_consistent:
        return False
    return True


def _image_data_url(image: str | Path | bytes, maximum_width: int = 1280) -> str:
    from PIL import Image

    raw = image if isinstance(image, bytes) else Path(image).read_bytes()
    with Image.open(io.BytesIO(raw)) as source:
        picture = source.convert("RGB")
        picture.thumbnail((maximum_width, maximum_width))
        output = io.BytesIO()
        picture.save(output, format="JPEG", quality=85, optimize=True)
    encoded = base64.b64encode(output.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"


class QwenService:
    def __init__(
        self,
        client: Any | None = None,
        redis_client: Any | None = None,
        settings: Settings | None = None,
        guard_factory: Callable[[Any, int], RedisConcurrencyGuard] = RedisConcurrencyGuard,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.settings = settings or get_settings()
        if client is not None:
            self.client = client
        else:
            if OpenAI is None:
                raise QwenReviewFailed("OpenAI SDK is not installed")
            self.client = OpenAI(
                api_key=self.settings.dashscope_api_key,
                base_url=self.settings.qwen_base_url,
                timeout=self.settings.qwen_timeout_seconds,
            )
        self.redis = redis_client
        self.guard_factory = guard_factory
        self.sleep = sleep

    def _prompt(
        self,
        candidate_label: str | None,
        similar_cases: Iterable[Any],
        ad_context: dict[str, Any] | None = None,
        audio_transcript: str | None = None,
    ) -> str:
        cases = json.dumps(list(similar_cases), ensure_ascii=False, default=str)
        labels = json.dumps(self.settings.risk_labels, ensure_ascii=False)
        ad_context_text = json.dumps(ad_context or {}, ensure_ascii=False, default=str)
        transcript_text = audio_transcript or "无"
        policy = (
            "违规标签判定口径：\n"
            "1. 夸大宣传：出现绝对化、保证性、无法证实或明显夸大的功效、收益、疗效、身份、荣誉、数据等宣传。\n"
            "2. 资质缺失：广告主、商品服务、行业类目、落地页、主体资质或商品证明不足，无法支持投放前审核。\n"
            "3. 特殊行业前置审查缺失：医疗、药品、医疗器械、保健食品等特殊行业缺少审查证明或批准文件。\n"
            "4. 禁投行业：烟草、电子烟等平台禁投或法律禁止发布广告的行业。\n"
            "5. 绝对化用语：出现国家级、最高级、最佳、全网第一、百分百等绝对化表述。\n"
            "6. 功效收益承诺：出现包治、根治、保证收益、稳赚、零风险、包过等确定性疗效、收益或效果承诺。\n"
            "7. 价格优惠误导：价格、赠品、优惠、限时免费等表述缺少条件或可能误导。\n"
            "8. 广告可识别性不足：素材以测评、分享、新闻、种草等形式发布但广告身份不清晰。\n"
            "9. 落地页不一致：素材承诺、商品、价格、人群与落地页或广告业务信息明显不一致。\n"
            "10. 违背社会良好风尚：宣扬或美化不尊老爱幼、嫌贫爱富、拜金攀比、歧视弱势、羞辱他人、违背伦理常理等负向价值导向。\n"
            "11. 无科学事实依据：传播缺少科学或事实依据的负面结论、恐吓性说法、伪科学判断、无根据贬损或误导性风险描述。\n"
            "12. 性感低俗：包含性暗示、擦边挑逗、低俗裸露、身体部位低俗展示或以低俗方式吸引注意。\n"
            "13. 暴恐：包含暴力恐怖、血腥残忍、恐怖主义、极端主义、威胁伤害、武器袭击等内容。\n"
            "若画面或文字命中上述任一口径，应判 risk=true，并选择最主要的一个违规标签；仅在没有这些风险时选择“正常”。\n"
        )
        return (
            "你是严格的广告投放合规审核员。请结合图片、广告业务信息、音频转写、候选标签和历史相似案例进行判断。\n"
            f"允许标签（只能选择其一）：{labels}\n{policy}候选标签：{candidate_label or '无'}\n"
            f"广告业务信息：{ad_context_text}\n"
            f"音频转写：{transcript_text}\n"
            f"历史相似案例：{cases}\n"
            "必须只输出合法 JSON（不要 Markdown），字段为：risk(bool)、label(string)、"
            "reason(非空 string)、confidence(0到1的 number)、need_human_review(bool)、"
            "evidence(string 数组)。输出必须是 json。"
        )

    def review(
        self,
        evidence_images: Iterable[str | Path | bytes],
        candidate_label: str | None = None,
        similar_cases: Iterable[Any] = (),
        ad_context: dict[str, Any] | None = None,
        audio_transcript: str | None = None,
    ) -> QwenReviewResult:
        images = list(evidence_images)
        if not 1 <= len(images) <= 3:
            raise ValueError("Qwen review requires 1 to 3 evidence images")
        content: list[dict[str, Any]] = [
            {"type": "text", "text": self._prompt(candidate_label, similar_cases, ad_context, audio_transcript)}
        ]
        for image in images:
            content.append({"type": "image_url", "image_url": {"url": _image_data_url(image)}})
        messages = [
            {"role": "system", "content": "你是严谨、保守的多模态广告合规审核员。"},
            {"role": "user", "content": content},
        ]
        guard = self.guard_factory(self.redis, self.settings.qwen_maximum_concurrency) if self.redis else None
        if guard:
            # lease 必须覆盖所有尝试、API timeout、指数退避及安全余量。
            guard.lease_ttl = (
                self.settings.qwen_maximum_retries * self.settings.qwen_timeout_seconds
                + sum(2**i for i in range(max(0, self.settings.qwen_maximum_retries - 1)))
                + 30
            )
        attempts = self.settings.qwen_maximum_retries
        try:
            if guard and not guard.acquire(timeout=self.settings.qwen_timeout_seconds):
                raise QwenConcurrencyUnavailable("Qwen concurrency permit unavailable")
            for attempt in range(attempts):
                try:
                    response = self.client.chat.completions.create(
                        model=self.settings.qwen_model,
                        messages=messages,
                        temperature=0,
                        response_format={"type": "json_object"},
                        max_tokens=self.settings.qwen_maximum_output_tokens,
                    )
                    raw = response.choices[0].message.content
                    if not isinstance(raw, str):
                        raise ValueError("Qwen response content is not text")
                    return QwenReviewResult.model_validate(
                        json.loads(raw),
                        context={"allowed_labels": self.settings.allowed_risk_labels},
                    )
                except Exception:  # validation and transient API failures both retry
                    if attempt + 1 < attempts:
                        self.sleep(2**attempt)
            # 不把 SDK 异常作为 cause 暴露，避免异常文本意外携带认证信息。
            raise QwenReviewFailed("Qwen review failed after configured retries")
        finally:
            if guard:
                guard.release()

    review_frames = review


QwenVLService = QwenService
