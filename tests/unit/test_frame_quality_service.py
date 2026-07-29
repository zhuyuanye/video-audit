from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from app.services.frame_quality_service import (assess_frame, compensate_frames,
                                                 insufficient_after_quality_filter,
                                                 remove_invalid_frame)


def test_black_and_corrupt_frames(tmp_path):
    black = tmp_path / "black.jpg"
    Image.new("RGB", (32, 32), "black").save(black)
    assert assess_frame(black).reason == "black_frame"
    broken = tmp_path / "broken.jpg"
    broken.write_bytes(b"bad")
    assert assess_frame(broken).reason == "corrupt_frame"


def test_blur_and_phash_duplicate(tmp_path):
    blurred = tmp_path / "blur.jpg"
    Image.fromarray(np.full((100, 100, 3), 128, dtype=np.uint8)).save(blurred)
    assert assess_frame(blurred).reason == "blurry_frame"
    sharp = tmp_path / "sharp.jpg"
    image = np.zeros((100, 100, 3), dtype=np.uint8)
    image[::2, ::2] = 255
    cv2.imwrite(str(sharp), image)
    result = assess_frame(sharp)
    assert result.valid
    assert assess_frame(sharp, [result.phash]).reason == "duplicate_frame"


def test_invalid_frame_removed_and_compensation(tmp_path):
    frame = tmp_path / "x.jpg"
    frame.write_bytes(b"x")
    remove_invalid_frame(frame, assess_frame(frame))
    assert not frame.exists()
    points, insufficient = compensate_frames(10, 1, minimum_frames=3, used_times=[1])
    assert len(points) == 2 and not insufficient


def test_compensation_uses_valid_count_not_attempted_count():
    points, insufficient = compensate_frames(20, 1, minimum_frames=5, maximum_frames=8,
                                             used_times=[1, 2, 3, 4, 5, 6, 7])
    assert len(points) == 4
    assert not set(points) & {1, 2, 3, 4, 5, 6, 7}
    assert not insufficient


def test_insufficient_is_decided_after_second_batch_filtering():
    assert not insufficient_after_quality_filter(3, 3)
    assert insufficient_after_quality_filter(2, 3)
