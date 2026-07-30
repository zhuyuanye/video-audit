"""音频 ASR 与转写文本审核。"""
from __future__ import annotations

import base64
import time
from pathlib import Path
from typing import Any, Callable

from app.config import Settings, get_settings
from app.schemas.audio import AudioEvidenceSegment, AudioReviewResult, AudioTranscript

try:
    from openai import OpenAI
except ImportError:  # pragma: no cover
    OpenAI = None  # type: ignore[assignment,misc]


class AudioReviewFailed(RuntimeError):
    """音频审核失败；上层按 AUDIO_REQUIRED 决定是否转人工。"""


class AudioReviewSkipped(RuntimeError):
    """音频审核被配置跳过。"""


def _content_text(content: Any) -> str:
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        chunks: list[str] = []
        for item in content:
            if isinstance(item, dict):
                text = item.get("text") or item.get("content")
                if isinstance(text, str):
                    chunks.append(text)
            elif isinstance(item, str):
                chunks.append(item)
        return "".join(chunks).strip()
    return ""


class AudioReviewService:
    def __init__(
        self,
        client: Any | None = None,
        settings: Settings | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.settings = settings or get_settings()
        self.sleep = sleep
        self.client = client

    def _client(self) -> Any:
        if self.client is not None:
            return self.client
        if OpenAI is None:
            raise AudioReviewFailed("OpenAI SDK is not installed")
        if not self.settings.dashscope_api_key or self.settings.dashscope_api_key == "CHANGE_ME_API_KEY":
            raise AudioReviewFailed("DASHSCOPE_API_KEY is not configured")
        self.client = OpenAI(
            api_key=self.settings.dashscope_api_key,
            base_url=self.settings.resolved_audio_asr_base_url,
            timeout=self.settings.audio_asr_timeout_seconds,
        )
        return self.client

    def transcribe(self, audio_path: str | Path) -> AudioTranscript:
        provider = self.settings.audio_asr_provider
        if provider == "disabled":
            raise AudioReviewSkipped("ASR provider disabled")
        if provider != "qwen_asr":
            raise AudioReviewFailed("unsupported ASR provider")
        path = Path(audio_path)
        if path.stat().st_size > self.settings.audio_maximum_bytes:
            raise AudioReviewFailed("audio file exceeds ASR size limit")
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        data_url = f"data:audio/wav;base64,{encoded}"
        attempts = max(1, self.settings.audio_asr_maximum_retries)
        for attempt in range(attempts):
            try:
                response = self._client().chat.completions.create(
                    model=self.settings.audio_asr_model,
                    messages=[
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "input_audio",
                                    "input_audio": {"data": data_url},
                                }
                            ],
                        }
                    ],
                    temperature=0,
                    stream=False,
                    extra_body={"asr_options": {"enable_itn": False}},
                )
                message = response.choices[0].message
                text = _content_text(getattr(message, "content", ""))
                annotations = getattr(message, "annotations", None) or []
                language = None
                if annotations and isinstance(annotations[0], dict):
                    language = annotations[0].get("language")
                return AudioTranscript(
                    text=text,
                    language=language,
                    raw_metadata={"provider": provider, "model": self.settings.audio_asr_model},
                )
            except Exception:
                if attempt + 1 < attempts:
                    self.sleep(2**attempt)
        raise AudioReviewFailed("ASR failed after configured retries")

    def review_transcript(self, transcript: AudioTranscript) -> AudioReviewResult:
        text = (transcript.text or "").strip()
        if not text:
            return AudioReviewResult.model_validate(
                {
                    "risk": False,
                    "label": "正常",
                    "reason": "未识别到可审核语音文本",
                    "confidence": 0.0,
                    "need_human_review": False,
                    "transcript": text,
                    "language": transcript.language,
                    "evidence_segments": [],
                },
                context={"allowed_labels": self.settings.allowed_risk_labels},
            )
        haystack = text.casefold()
        matches: list[AudioEvidenceSegment] = []
        best_label: str | None = None
        best_keyword: str | None = None
        for label, keywords in self.settings.audio_risk_keywords.items():
            if label not in self.settings.allowed_risk_labels:
                continue
            for keyword in keywords:
                if keyword.casefold() in haystack:
                    best_label = best_label or label
                    best_keyword = best_keyword or keyword
                    matches.append(
                        AudioEvidenceSegment(
                            start=None,
                            end=None,
                            text=text[:240],
                            label=label,
                            keyword=keyword,
                        )
                    )
        if matches and best_label:
            return AudioReviewResult.model_validate(
                {
                    "risk": True,
                    "label": best_label,
                    "reason": f"音频转写命中风险关键词：{best_keyword}",
                    "confidence": min(0.95, 0.78 + 0.04 * len(matches)),
                    "need_human_review": False,
                    "transcript": text,
                    "language": transcript.language,
                    "evidence_segments": [item.model_dump(mode="json") for item in matches[:3]],
                },
                context={"allowed_labels": self.settings.allowed_risk_labels},
            )
        return AudioReviewResult.model_validate(
            {
                "risk": False,
                "label": "正常",
                "reason": "音频转写文本未命中风险规则",
                "confidence": 0.2,
                "need_human_review": False,
                "transcript": text,
                "language": transcript.language,
                "evidence_segments": [],
            },
            context={"allowed_labels": self.settings.allowed_risk_labels},
        )
