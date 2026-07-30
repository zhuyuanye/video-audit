from __future__ import annotations

import io
from types import SimpleNamespace

from PIL import Image

from app.config import Settings
from app.services.qwen_service import QwenService, should_call_qwen


def response(payload: str):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=payload))])


class FakeCompletions:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.kwargs = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        item = next(self.responses)
        if isinstance(item, Exception):
            raise item
        return response(item)


class FakeClient:
    def __init__(self, responses):
        self.chat = SimpleNamespace(completions=FakeCompletions(responses))


class FakeRedis:
    def __init__(self):
        self.value = 0
        self.eval_calls = []

    def eval(self, script, numkeys, key, *args):
        self.eval_calls.append((script, numkeys, key, args))
        if "ZADD" in script:
            self.value += 1
            return 1
        self.value -= 1
        return 1


def jpeg() -> bytes:
    stream = io.BytesIO()
    Image.new("RGB", (20, 20), "red").save(stream, format="PNG")
    return stream.getvalue()


def test_service_sends_json_options_and_multiple_data_urls():
    payload = '{"risk":true,"label":"夸大宣传","reason":"绝对化宣传","confidence":0.8,"need_human_review":false,"evidence":["图1"]}'
    client = FakeClient([payload])
    service = QwenService(client=client, settings=Settings(_env_file=None))
    result = service.review([jpeg(), jpeg()], candidate_label="夸大宣传", similar_cases=[{"label": "夸大宣传"}])
    assert result.label == "夸大宣传"
    kwargs = client.chat.completions.kwargs
    assert kwargs["temperature"] == 0
    assert kwargs["response_format"] == {"type": "json_object"}
    content = kwargs["messages"][1]["content"]
    urls = [part["image_url"]["url"] for part in content if part["type"] == "image_url"]
    assert len(urls) == 2 and all(url.startswith("data:image/jpeg;base64,") for url in urls)
    assert "json" in content[0]["text"]


def test_service_uses_injected_label_dictionary_for_prompt_and_validation():
    payload = '{"risk":true,"label":"自定义","reason":"命中","confidence":0.8,"need_human_review":false,"evidence":[]}'
    settings = Settings(_env_file=None, RISK_LABELS="自定义,正常")
    client = FakeClient([payload])
    result = QwenService(client=client, settings=settings).review([jpeg()])
    assert result.label == "自定义"
    assert '"自定义"' in client.chat.completions.kwargs["messages"][1]["content"][0]["text"]


def test_service_prompt_includes_ad_context_and_audio_transcript():
    payload = '{"risk":true,"label":"功效收益承诺","reason":"声音承诺收益","confidence":0.9,"need_human_review":false,"evidence":[]}'
    settings = Settings(_env_file=None)
    client = FakeClient([payload])
    QwenService(client=client, settings=settings).review(
        [jpeg()],
        ad_context={"product_name": "金融课", "industry_category": "金融"},
        audio_transcript="保证收益",
    )
    prompt = client.chat.completions.kwargs["messages"][1]["content"][0]["text"]
    assert "广告投放合规审核员" in prompt
    assert "金融课" in prompt
    assert "保证收益" in prompt


def test_service_retries_invalid_json_and_releases_permit():
    client = FakeClient(["not json", '{"risk":false,"label":"正常","reason":"无","confidence":0.2,"need_human_review":false,"evidence":[]}'])
    redis = FakeRedis()
    service = QwenService(client=client, redis_client=redis, settings=Settings(_env_file=None), sleep=lambda _: None)
    assert service.review([jpeg()]).label == "正常"
    assert redis.value == 0
    assert len(redis.eval_calls) == 2
    assert "ZREMRANGEBYSCORE" in redis.eval_calls[0][0]
    assert "ZREM" in redis.eval_calls[1][0]
    assert redis.eval_calls[0][3][3] - redis.eval_calls[0][3][0] > 180  # 3*60 + backoff + safety margin


def test_trigger_boundaries():
    assert should_call_qwen(0.74, False, True, False) is False
    assert should_call_qwen(0.75, False, True, False) is True
    assert should_call_qwen(0.95, True, True, False) is True
    assert should_call_qwen(0.9501, True, True, False) is False
    assert should_call_qwen(0.1, False, False, False) is False
    assert should_call_qwen(0.1, False, False, True) is False
    assert should_call_qwen(0.0, False, True, False, has_knowledge_hit=False) is True
    assert should_call_qwen(0.0, False, False, False, has_knowledge_hit=False) is False
