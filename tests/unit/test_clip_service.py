from __future__ import annotations

import sys
import types

from app.config import Settings
from app.services.clip_service import ClipService


class _Tensor:
    shape = (2, 512)

    def detach(self): return self
    def cpu(self): return self
    def to(self, device):
        return self
    def tolist(self): return [[1.0] + [0.0] * 511 for _ in range(self.shape[0])]


def test_clip_lazy_load_eval_rgb_batch_and_normalize(monkeypatch):
    calls = []
    model = types.SimpleNamespace(encode_image=lambda batch: _Tensor(), eval=lambda: calls.append("eval"))
    open_clip = types.SimpleNamespace(create_model_and_transforms=lambda *args, **kwargs: (calls.append((args, kwargs)) or (model, None, lambda image: image)))
    class NoGrad:
        def __enter__(self): pass
        def __exit__(self, *args): pass
    torch = types.SimpleNamespace(stack=lambda values: _Tensor(), no_grad=lambda: NoGrad(),
                                  nn=types.SimpleNamespace(functional=types.SimpleNamespace(normalize=lambda value, **kwargs: value)))
    monkeypatch.setitem(sys.modules, "open_clip", open_clip)
    monkeypatch.setitem(sys.modules, "torch", torch)
    settings = Settings(_env_file=None)
    service = ClipService(settings)
    image = types.SimpleNamespace(convert=lambda mode: calls.append(mode) or "rgb")
    assert len(service.encode_images([image, image])) == 2
    service.encode_images([image])
    assert calls.count("eval") == 1
    assert calls[0] == (("ViT-B-32",), {"pretrained": "openai", "device": "cpu"})
    assert "RGB" in calls


def test_clip_encodes_multiple_batches_in_order():
    devices = []
    class Tensor(_Tensor):
        def __init__(self, count): self.shape = (count, 512)
        def to(self, device):
            devices.append(device)
            return self
    class Torch:
        class nn:
            class functional:
                normalize = staticmethod(lambda value, **kwargs: value)
        def stack(self, values): return Tensor(len(values))
        def no_grad(self):
            class Context:
                def __enter__(self): pass
                def __exit__(self, *args): pass
            return Context()
    class Model:
        def eval(self): pass
        def encode_image(self, batch): return batch
    settings = Settings(_env_file=None)
    settings.clip_batch_size = 2
    settings.clip_device = "cuda"
    service = ClipService(settings)
    service._model, service._preprocess, service._torch = Model(), lambda image: image, Torch()
    image = types.SimpleNamespace(convert=lambda mode: image)
    assert len(service.encode_images([image, image, image])) == 3
    assert devices == ["cuda", "cuda"]
