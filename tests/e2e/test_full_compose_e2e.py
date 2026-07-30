from __future__ import annotations

import os
import shutil
import subprocess
import time
import uuid
from pathlib import Path

import httpx
import pytest


pytestmark = [pytest.mark.e2e, pytest.mark.full_e2e]


@pytest.mark.skipif(os.getenv("RUN_FULL_E2E") != "1", reason="set RUN_FULL_E2E=1")
def test_full_compose_upload_qwen_success_and_failure(tmp_path: Path):
    project = f"video-audit-e2e-{uuid.uuid4().hex[:10]}"
    port_base = 20000 + int(uuid.uuid4().hex[:4], 16) % 20000
    api_port = port_base
    temp_data = tmp_path / "data"
    temp_data.mkdir()
    env = os.environ.copy()
    env.update({"DATA_DIR_HOST": str(temp_data),
                "MILVUS_COLLECTION": f"e2e_{uuid.uuid4().hex}",
                "QWEN_MOCK_MODE": "sequence",
                "API_PORT": str(api_port),
                "POSTGRES_PORT": str(port_base + 1),
                "REDIS_PORT": str(port_base + 2),
                "MILVUS_PORT": str(port_base + 3),
                "MILVUS_HEALTH_PORT": str(port_base + 4)})
    compose = ["docker", "compose", "--project-name", project, "--profile", "app", "--env-file", ".env.example",
               "-f", "compose.yaml", "-f", "compose.e2e.yaml"]
    video = tmp_path / "e2e.mp4"
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=size=96x96:rate=12",
                    "-t", "2", "-pix_fmt", "yuv420p", str(video)], check=True,
                   capture_output=True)
    try:
        subprocess.run([*compose, "up", "-d", "--build"], check=True, timeout=900, env=env)
        with httpx.Client(base_url=f"http://localhost:{api_port}", timeout=10, trust_env=False) as client:
            ready = False
            for _ in range(30):
                try:
                    if client.get("/health/live").is_success:
                        ready = True
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(1)
            assert ready, "API did not become ready"

            def submit_and_wait(asset: Path):
                with asset.open("rb") as stream:
                    response = client.post("/api/v1/audit/videos",
                        data={
                            "advertiser_id": "adv-e2e",
                            "product_name": "品牌食品",
                            "industry_category": "食品",
                            "landing_page_url": "https://landing.example/e2e",
                            "target_audience": "成人",
                            "ad_title": "品牌食品推广",
                            "qualification_status": "provided",
                            "pre_review_status": "not_required",
                        },
                        files={"file": ("e2e.mp4", stream, "video/mp4")})
                assert response.is_success, response.text
                payload = response.json()
                task_id = payload["task_id"]
                deadline = time.time() + 300
                task_payload = None
                while time.time() < deadline:
                    task_response = client.get(f"/api/v1/audit/tasks/{task_id}")
                    assert task_response.is_success, task_response.text
                    task_payload = task_response.json()
                    if task_payload.get("status") in {"completed", "manual_review", "failed"}:
                        break
                    time.sleep(2)
                assert task_payload is not None
                return task_payload

            first_task = submit_and_wait(video)
            assert first_task["status"] == "completed"
            first_result = client.get(f"/api/v1/audit/videos/{first_task['video_id']}/result")
            assert first_result.is_success
            assert first_result.json()["decision_source"] == "qwen_vl"
            evidence = first_result.json().get("evidence_frames") or []
            assert evidence
            download = client.get(evidence[0]["evidence_url"])
            assert download.is_success

            second_task = submit_and_wait(video)
            assert second_task["status"] == "manual_review"
            result = client.get(f"/api/v1/audit/videos/{second_task['video_id']}/result")
            assert result.is_success
            assert result.json().get("need_human_review") is True
            assert result.json().get("decision_source") == "manual_review"
            assert "Qwen" in result.json().get("reason", "")

            corrupt = tmp_path / "broken.mp4"
            corrupt.write_bytes(b"not-a-video")
            assert submit_and_wait(corrupt)["status"] == "failed"

            black = tmp_path / "black.mp4"
            subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=black:s=96x96:r=12",
                            "-t", "2", "-pix_fmt", "yuv420p", str(black)], check=True,
                           capture_output=True)
            black_task = submit_and_wait(black)
            assert black_task["status"] == "manual_review"
            black_result = client.get(f"/api/v1/audit/videos/{black_task['video_id']}/result")
            assert black_result.is_success
            assert black_result.json().get("need_human_review") is True
    finally:
        video.unlink(missing_ok=True)
        cleanup = subprocess.run([*compose, "down", "-v"], check=False, timeout=180, env=env)
        assert cleanup.returncode == 0
        shutil.rmtree(temp_data, ignore_errors=True)
        assert not temp_data.exists()
