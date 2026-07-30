from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.config import Settings
from app.schemas.audio import AudioTranscript
from app.services.audio_review_service import AudioReviewService, AudioReviewSkipped


def response(content: str):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content, annotations=[{"language": "zh"}]))])


class FakeCompletions:
    def __init__(self):
        self.kwargs = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        return response("这款产品百分百有效")


class FakeClient:
    def __init__(self):
        self.chat = SimpleNamespace(completions=FakeCompletions())


def test_disabled_provider_skips_asr(tmp_path):
    service = AudioReviewService(settings=Settings(_env_file=None, audio_asr_provider="disabled"))
    with pytest.raises(AudioReviewSkipped):
        service.transcribe(tmp_path / "x.wav")


def test_keyword_review_returns_audio_risk():
    settings = Settings(_env_file=None)
    result = AudioReviewService(settings=settings).review_transcript(
        AudioTranscript(text="这个偏方没有副作用，保证收益", language="zh")
    )
    assert result.risk is True
    assert result.label in {"无科学事实依据", "夸大宣传"}
    assert result.evidence_segments
    assert result.confidence > 0.75


def test_qwen_asr_sends_input_audio_data_url(tmp_path):
    audio = tmp_path / "a.wav"
    audio.write_bytes(b"RIFFxxxxWAVE")
    settings = Settings(
        _env_file=None,
        audio_asr_provider="qwen_asr",
        dashscope_api_key="test-key",
    )
    client = FakeClient()
    transcript = AudioReviewService(client=client, settings=settings).transcribe(audio)
    assert transcript.text == "这款产品百分百有效"
    kwargs = client.chat.completions.kwargs
    assert kwargs["model"] == "qwen3-asr-flash"
    content = kwargs["messages"][0]["content"][0]
    assert content["type"] == "input_audio"
    assert content["input_audio"]["data"].startswith("data:audio/wav;base64,")
    assert kwargs["extra_body"]["asr_options"] == {"enable_itn": False}
