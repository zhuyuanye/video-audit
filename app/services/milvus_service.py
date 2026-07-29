"""Milvus 2.6 vector search and knowledge-frame writes."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

from app.config import Settings, get_settings


@dataclass(frozen=True)
class VectorHit:
    id: int
    similarity: float
    label: str
    source_id: str | None = None
    source_type: str | None = None
    frame_id: int | None = None
    timestamp: float | None = None
    reason: str | None = None
    image_path: str | None = None
    model_version: str | None = None
    enabled: bool = True


class MilvusService:
    def __init__(self, settings: Settings | None = None, client: Any = None) -> None:
        self.settings = settings or get_settings()
        self._client = client

    @property
    def client(self) -> Any:
        if self._client is None:
            try:
                from pymilvus import MilvusClient
                self._client = MilvusClient(uri=self.settings.milvus_uri)
            except Exception as exc:  # pragma: no cover
                raise RuntimeError("Milvus client is unavailable") from exc
        return self._client

    def _check_version(self, model_version: str | None) -> str:
        version = model_version or self.settings.clip_model_version
        if version != self.settings.clip_model_version:
            raise ValueError("Milvus model_version does not match configured CLIP model")
        return version

    @staticmethod
    def _vectors(embeddings: Sequence[float] | Sequence[Sequence[float]]) -> list[list[float]]:
        if not embeddings:
            return []
        first = embeddings[0]  # type: ignore[index]
        return [list(embeddings)] if isinstance(first, (int, float)) else [list(v) for v in embeddings]  # type: ignore[arg-type]

    def search(
        self,
        embeddings: Sequence[float] | Sequence[Sequence[float]],
        model_version: str | None = None,
        threshold: float | None = None,
    ) -> list[list[VectorHit]]:
        version = self._check_version(model_version)
        vectors = self._vectors(embeddings)
        if any(len(vector) != 512 for vector in vectors):
            raise ValueError("Milvus embedding dimension must be 512")
        if not vectors:
            return []
        results = self.client.search(
            collection_name=self.settings.milvus_collection,
            data=vectors,
            anns_field="embedding",
            limit=self.settings.milvus_top_k,
            filter=f'enabled == true and model_version == "{version}"',
            search_params={"metric_type": "COSINE"},
            output_fields=["source_id", "source_type", "frame_id", "timestamp", "label",
                           "reason", "image_path", "model_version", "enabled"],
        )
        minimum = self.settings.milvus_similarity_threshold if threshold is None else threshold
        return [[self._hit(hit, version) for hit in query_hits
                 if float(self._value(hit, "distance")) >= minimum] for query_hits in results]

    @staticmethod
    def _value(hit: Any, key: str, default: Any = None) -> Any:
        if isinstance(hit, dict):
            return hit.get(key, default)
        try:
            return hit[key]
        except Exception:
            return getattr(hit, key, default)

    def _hit(self, hit: Any, version: str) -> VectorHit:
        entity = self._value(hit, "entity", {}) or {}
        if hasattr(entity, "get"):
            get = entity.get
        else:
            get = lambda key, default=None: self._value(entity, key, default)
        return VectorHit(
            id=int(self._value(hit, "id", get("id"))),
            similarity=float(self._value(hit, "distance")),
            source_id=get("source_id"), source_type=get("source_type"),
            frame_id=get("frame_id"), timestamp=get("timestamp"),
            label=self._required_label(get("label")), reason=get("reason"), image_path=get("image_path"),
            model_version=get("model_version", version), enabled=bool(get("enabled", True)),
        )

    @staticmethod
    def _required_label(label: Any) -> str:
        if not isinstance(label, str) or not label:
            raise ValueError("Milvus hit is missing required label")
        return label

    def upsert_knowledge_frame(self, record: dict[str, Any]) -> Any:
        if not record.get("model_version"):
            raise ValueError("knowledge frame requires model_version")
        version = self._check_version(record.get("model_version"))
        if "id" not in record:
            raise ValueError("knowledge frame requires stable INT64 id")
        vector_id = int(record["id"])
        if not 1 <= vector_id <= 2**63 - 1:
            raise ValueError("knowledge frame id must be an INT64 in 1..2^63-1")
        required = {"source_id", "source_type", "frame_id", "timestamp", "label", "reason",
                    "image_path", "enabled", "create_time", "embedding"}
        if (not required.issubset(record) or len(record["embedding"]) != 512 or
                not isinstance(record["label"], str) or not record["label"]):
            raise ValueError("knowledge frame is missing required fields or has non-512 embedding")
        row = dict(record, id=vector_id, model_version=version)
        return self.client.upsert(collection_name=self.settings.milvus_collection, data=[row])

    def disable_knowledge_frame(self, vector_id: int, model_version: str | None = None) -> Any:
        version = self._check_version(model_version)
        if not 1 <= int(vector_id) <= 2**63 - 1:
            raise ValueError("vector_id must be an INT64 in 1..2^63-1")
        return self.client.upsert(collection_name=self.settings.milvus_collection,
                                  data=[{"id": int(vector_id), "enabled": False,
                                         "model_version": version}], partial_update=True)
