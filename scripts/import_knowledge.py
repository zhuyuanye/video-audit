"""Safely import knowledge assets and enqueue their embedding jobs."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import uuid
from pathlib import Path
from typing import Any

# Make ``python scripts/import_knowledge.py`` behave like project scripts
# executed from the repository root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings
from app.dependencies import get_db, get_redis
from app.repositories.knowledge_repository import create_source

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".avi"}
MAX_ASSET_BYTES = 200 * 1024 * 1024


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def discover_assets(directory: str | Path) -> list[Path]:
    root = Path(directory).resolve()
    if not root.is_dir():
        raise ValueError("input directory does not exist")
    assets: list[Path] = []
    for path in root.rglob("*"):
        if path.is_symlink() or not path.is_file():
            continue
        if path.suffix.lower() in ALLOWED_IMAGE_EXTENSIONS | ALLOWED_VIDEO_EXTENSIONS:
            assets.append(path)
    return sorted(assets)


def import_directory(directory: str | Path, label: str, reason: str,
                     *, dry_run: bool = True, settings: Any = None,
                     session: Any = None, redis_client: Any = None) -> dict[str, Any]:
    settings = settings or get_settings()
    if label not in settings.allowed_risk_labels or label == "正常":
        raise ValueError("label must be an allowed non-normal risk label")
    if not reason.strip():
        raise ValueError("reason is required")
    assets = discover_assets(directory)
    summary = {"count": len(assets), "enqueued": 0, "failed": 0, "dry_run": dry_run}
    if dry_run:
        return summary
    own_session = session is None
    if own_session:
        session = next(get_db())
    for asset in assets:
        created: list[Path] = []
        source_id: str | None = None
        try:
            if asset.stat().st_size > MAX_ASSET_BYTES:
                raise ValueError("asset_too_large")
            source_id = uuid.uuid4().hex
            source_dir = Path(settings.data_dir) / "knowledge" / source_id
            source_dir.mkdir(parents=True, exist_ok=False)
            destination = source_dir / f"{uuid.uuid4().hex}{asset.suffix.lower()}"
            shutil.copy2(asset, destination)
            created.append(destination)
            source_type = "image" if asset.suffix.lower() in ALLOWED_IMAGE_EXTENSIONS else "video"
            create_source(session, source_id, source_type, label=label, reason=reason,
                          status="processing", file_path=str(destination), file_hash=_sha256(destination))
            session.commit()
            if redis_client is None:
                redis_client = get_redis()
            from rq import Queue
            from app.workers.knowledge_worker import process_knowledge_source
            Queue("audit_queue", connection=redis_client).enqueue(process_knowledge_source, source_id)
            summary["enqueued"] += 1
        except Exception:
            summary["failed"] += 1
            session.rollback()
            if source_id is not None:
                try:
                    from app.repositories.knowledge_repository import update_source_status
                    update_source_status(session, source_id, "failed")
                    session.commit()
                except Exception:
                    session.rollback()
            for path in created:
                path.unlink(missing_ok=True)
            # One bad asset must not undo already committed/enqueued assets.
            continue
    if own_session:
        session.close()
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="导入知识库素材")
    parser.add_argument("directory")
    parser.add_argument("--label", required=True)
    parser.add_argument("--reason", required=True)
    parser.add_argument("--apply", action="store_true",
                        help="复制、写入数据库并入队；默认仅预览")
    args = parser.parse_args(argv)
    try:
        print(json.dumps(import_directory(args.directory, args.label, args.reason,
                                          dry_run=not args.apply), ensure_ascii=False))
        return 0
    except Exception as exc:
        print(json.dumps({"error": "import_failed"}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
