from types import SimpleNamespace
from unittest.mock import patch

from app.services.scene_detection_service import detect_keyframe_times


class TC:
    def __init__(self, seconds): self.seconds = seconds
    def get_seconds(self): return self.seconds


def test_scene_midpoints_and_supplemental_points(clean_settings):
    scenes = [(TC(0), TC(2)), (TC(4), TC(6))]
    with patch("scenedetect.detect", return_value=scenes) as detect:
        points = detect_keyframe_times("v.mp4", 10, clean_settings)
    assert 1.0 in points and 5.0 in points
    assert 3 <= len(points) <= 5
    detector = detect.call_args.args[1]
    assert detector._threshold == 27.0
    assert all(0 < point < 10 for point in points)


def test_long_video_respects_maximum(clean_settings):
    scenes = [(TC(i), TC(i + 1)) for i in range(0, 60, 2)]
    with patch("scenedetect.detect", return_value=scenes):
        assert len(detect_keyframe_times("v.mp4", 60, clean_settings)) <= 12


def test_short_and_medium_video_cap_scene_overflow_and_cover_tail(clean_settings):
    for duration, maximum in ((10, 5), (30, 8)):
        scenes = [(TC(i), TC(i + 0.5)) for i in range(0, int(duration), 1)]
        with patch("scenedetect.detect", return_value=scenes):
            points = detect_keyframe_times("v.mp4", duration, clean_settings)
        assert len(points) <= maximum
        assert max(points) > duration * 0.6
        assert points == sorted(set(points))
