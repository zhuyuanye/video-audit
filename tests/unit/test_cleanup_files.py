from __future__ import annotations

import os
from pathlib import Path

from scripts.cleanup_files import cleanup_files


def test_cleanup_dry_run_and_apply_only_allowed_dirs(tmp_path: Path):
    old = tmp_path / "uploads" / "old.bin"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"123")
    (tmp_path / "knowledge").mkdir()
    protected = tmp_path / "knowledge" / "keep.bin"
    protected.write_bytes(b"456")
    timestamp = 1000.0 - 10 * 86400
    os.utime(old, (timestamp, timestamp))
    os.utime(protected, (timestamp, timestamp))
    preview = cleanup_files(tmp_path, upload_days=3, now=1000.0)
    assert preview["dry_run"] and preview["files"] == 1 and old.exists() and protected.exists()
    applied = cleanup_files(tmp_path, upload_days=3, dry_run=False, now=1000.0)
    assert not old.exists() and protected.exists() and applied["bytes"] == 3
