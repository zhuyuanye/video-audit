"""Retention cleanup limited to transient data directories."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings


def cleanup_files(data_dir: str | Path, *, upload_days: int = 3,
                  frame_days: int = 1, evidence_days: int = 180,
                  dry_run: bool = True, now: float | None = None) -> dict[str, Any]:
    root = Path(data_dir).resolve()
    retention = {"uploads": upload_days, "frames": frame_days,
                 "evidence": evidence_days, "temp": frame_days}
    now = time.time() if now is None else now
    summary: dict[str, Any] = {"dry_run": dry_run, "files": 0, "bytes": 0, "directories": {}}
    for name, days in retention.items():
        base = (root / name).resolve()
        if not base.is_relative_to(root) or not base.is_dir():
            continue
        count = size = 0
        cutoff = now - max(0, days) * 86400
        for path in base.rglob("*"):
            if path.is_symlink() or not path.is_file():
                continue
            resolved = path.resolve()
            if not resolved.is_relative_to(base) or path.stat().st_mtime > cutoff:
                continue
            count += 1
            size += path.stat().st_size
            if not dry_run:
                path.unlink(missing_ok=True)
        summary["directories"][name] = {"files": count, "bytes": size}
        summary["files"] += count
        summary["bytes"] += size
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="清理临时审核文件")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    try:
        settings = get_settings()
        print(json.dumps(cleanup_files(settings.data_dir,
            upload_days=settings.storage_upload_retention_days,
            frame_days=settings.storage_frame_retention_days,
            evidence_days=settings.storage_evidence_retention_days,
            dry_run=not args.apply), ensure_ascii=False))
        return 0
    except Exception:
        print(json.dumps({"error": "cleanup_failed"}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
