from __future__ import annotations

import pytest

from app.config import Settings
from app.services.milvus_service import MilvusService


class Client:
    def __init__(self): self.kwargs = None; self.upserts = []
    def search(self, **kwargs):
        self.kwargs = kwargs
        return [[{"id": 1, "distance": 0.90, "entity": {"label": "weapon", "model_version": kwargs["filter"]}}],
                [{"id": 2, "distance": 0.80, "entity": {"label": "weapon"}}]]
    def upsert(self, **kwargs): self.upserts.append(kwargs); return {"upsert_count": 1}


def test_milvus_filter_direct_similarity_and_dimension():
    settings = Settings(_env_file=None)
    client = Client()
    service = MilvusService(settings, client)
    hits = service.search([[1.0] + [0.0] * 511, [0.0] * 512])
    assert [hit.id for hit in hits[0]] == [1]
    assert hits[0][0].similarity == 0.90
    assert "enabled == true" in client.kwargs["filter"]
    assert settings.clip_model_version in client.kwargs["filter"]
    assert client.kwargs["limit"] == 5 and client.kwargs["search_params"]["metric_type"] == "COSINE"
    assert "label" in client.kwargs["output_fields"]
    with pytest.raises(ValueError): service.search([0.0] * 511)
    with pytest.raises(ValueError): service.search([0.0] * 512, model_version="other")


def test_milvus_upsert_requires_same_version_and_512_dimensions():
    settings = Settings(_env_file=None)
    client = Client()
    service = MilvusService(settings, client)
    record = {"id": 9, "model_version": settings.clip_model_version, "embedding": [0.0] * 512,
              "source_id": "s", "source_type": "image", "frame_id": 1, "timestamp": 0.0,
              "label": "x", "reason": "r", "image_path": "x.jpg", "enabled": True, "create_time": 1}
    service.upsert_knowledge_frame(record)
    assert client.upserts[0]["data"][0]["model_version"] == settings.clip_model_version
    service.disable_knowledge_frame(9)
    assert client.upserts[1]["partial_update"] is True
    with pytest.raises(ValueError): service.upsert_knowledge_frame({**record, "model_version": "old"})
    with pytest.raises(ValueError): service.upsert_knowledge_frame({**record, "id": 2**63})
