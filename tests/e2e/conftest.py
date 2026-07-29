from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest


pytestmark = pytest.mark.e2e


@pytest.fixture
def generated_video(tmp_path: Path):
    def make(color: str = "testsrc=size=96x96:rate=12") -> Path:
        output = tmp_path / f"video-{len(list(tmp_path.iterdir()))}.mp4"
        subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", color,
                        "-t", "2", "-pix_fmt", "yuv420p", str(output)],
                       check=True, capture_output=True)
        return output
    return make


def pytest_collection_modifyitems(config, items):
    skip = pytest.mark.skip(reason="set RUN_E2E=1 to run media E2E tests")
    for item in items:
        if "full_e2e" in item.keywords:
            if os.getenv("RUN_FULL_E2E") == "1":
                continue
        elif os.getenv("RUN_E2E") == "1":
            continue
        if "e2e" in item.keywords:
            item.add_marker(skip)
