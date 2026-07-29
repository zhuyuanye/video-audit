from __future__ import annotations

from pathlib import Path

from scripts import benchmark


def test_benchmark_json_structure(monkeypatch, tmp_path: Path):
    class Metadata:
        duration = 2.0
    monkeypatch.setattr(benchmark, "get_settings", lambda: object())
    import app.services.video_probe_service as probe
    import app.services.scene_detection_service as scene
    import app.services.frame_extraction_service as extraction
    import app.services.frame_quality_service as quality
    monkeypatch.setattr(probe, "probe_video", lambda path: Metadata())
    monkeypatch.setattr(probe, "validate_video", lambda *args, **kwargs: True)
    monkeypatch.setattr(scene, "detect_keyframe_times", lambda *args: [0.5, 1.0])
    monkeypatch.setattr(extraction, "extract_frames", lambda *args: [tmp_path / "a.jpg", tmp_path / "b.jpg"])
    monkeypatch.setattr(quality, "assess_frame", lambda *args, **kwargs: type("Q", (), {"valid": True})())
    result = benchmark.run_benchmark("video.mp4")
    assert {"planned_frames", "extracted_frames", "valid_frames", "timings_ms"} <= result.keys()
    assert "include_ai" not in result
