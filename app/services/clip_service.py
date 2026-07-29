"""OpenCLIP embedding service (lazy, CPU/API safe)."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

from app.config import Settings, get_settings


class ClipService:
    """Load OpenCLIP once per service instance and encode RGB images."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._model: Any = None
        self._preprocess: Any = None
        self._torch: Any = None

    def _load(self) -> None:
        if self._model is not None:
            return
        if self.settings.clip_model_name != "ViT-B-32" or self.settings.clip_pretrained != "openai":
            raise ValueError("CLIP model must be ViT-B-32/openai")
        version = self.settings.clip_model_version
        if not all(part in version for part in ("ViT-B-32", "openai", "preprocess-", "dim512")):
            raise ValueError("clip_model_version does not match ViT-B-32/openai preprocessing dim512")
        try:
            import open_clip
            import torch
        except Exception as exc:  # pragma: no cover - exercised by deployment
            raise RuntimeError("OpenCLIP dependencies are unavailable") from exc
        model, _, preprocess = open_clip.create_model_and_transforms(
            "ViT-B-32", pretrained="openai", device=self.settings.clip_device
        )
        model.eval()
        self._model, self._preprocess, self._torch = model, preprocess, torch

    @staticmethod
    def _open_rgb(image: str | Path | Any) -> Any:
        try:
            from PIL import Image
            if isinstance(image, (str, Path)):
                with Image.open(image) as opened:
                    return opened.convert("RGB")
            return image.convert("RGB")
        except Exception as exc:
            raise ValueError(f"无法读取图片或转换为 RGB: {image}") from exc

    def encode_images(self, images: Sequence[str | Path | Any]) -> list[list[float]]:
        if not images:
            return []
        self._load()
        try:
            tensors = [self._preprocess(self._open_rgb(image)) for image in images]
            output: list[list[float]] = []
            batch_size = max(1, self.settings.clip_batch_size)
            with self._torch.no_grad():
                for start in range(0, len(tensors), batch_size):
                    batch = self._torch.stack(tensors[start:start + batch_size]).to(self.settings.clip_device)
                    vectors = self._model.encode_image(batch)
                    vectors = self._torch.nn.functional.normalize(vectors, p=2, dim=-1)
                    if len(vectors.shape) != 2 or vectors.shape[1] != 512:
                        raise ValueError(f"CLIP embedding dimension must be 512, got {tuple(vectors.shape)}")
                    output.extend(vectors.detach().cpu().tolist())
            return output
        except ValueError:
            raise
        except Exception as exc:
            raise RuntimeError("CLIP 图片编码失败") from exc

    def encode_image(self, image: str | Path | Any) -> list[float]:
        vectors = self.encode_images([image])
        return vectors[0]


_service: ClipService | None = None


def get_clip_service() -> ClipService:
    global _service
    if _service is None:
        _service = ClipService()
    return _service
