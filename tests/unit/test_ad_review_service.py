from __future__ import annotations

from types import SimpleNamespace

from app.config import Settings
from app.services.ad_review_service import AdReviewService


def video(**kwargs):
    defaults = {
        "advertiser_id": "adv-1",
        "product_name": "健康课程",
        "industry_category": "教育培训",
        "landing_page_url": "https://landing.example/ad",
        "target_audience": "成人",
        "ad_title": "课程推广",
        "qualification_status": "provided",
        "pre_review_status": "not_required",
    }
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


def test_ad_review_passes_complete_common_ad_materials() -> None:
    result = AdReviewService(Settings(_env_file=None)).review(video(industry_category="食品"))
    assert result.risk is False
    assert result.risk_level == "pass"
    assert result.label == "正常"


def test_missing_required_materials_go_to_manual_review() -> None:
    result = AdReviewService(Settings(_env_file=None)).review(video(advertiser_id="", landing_page_url=""))
    assert result.need_human_review is True
    assert result.risk_level == "manual_review"
    assert "广告主 ID" in result.missing_materials
    assert "落地页 URL" in result.missing_materials


def test_sensitive_industry_requires_qualification_and_pre_review() -> None:
    result = AdReviewService(Settings(_env_file=None)).review(
        video(industry_category="医疗器械", qualification_status="missing", pre_review_status="missing")
    )
    labels = {item["label"] for item in result.issues}
    assert result.need_human_review is True
    assert "资质缺失" in labels
    assert "特殊行业前置审查缺失" in labels


def test_audio_claim_promise_becomes_reject() -> None:
    audio = SimpleNamespace(transcript="现在报名，稳赚，保证收益，零风险。")
    result = AdReviewService(Settings(_env_file=None)).review(video(industry_category="金融", pre_review_status="not_required"), audio)
    assert result.risk is True
    assert result.risk_level == "reject"
    assert result.label == "功效收益承诺"
    assert result.need_human_review is False


def test_prohibited_industry_is_rejected() -> None:
    result = AdReviewService(Settings(_env_file=None)).review(video(industry_category="电子烟"))
    assert result.risk_level == "reject"
    assert result.label == "禁投行业"
