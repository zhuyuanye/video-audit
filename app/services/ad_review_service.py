"""广告投放合规规则审核。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

from app.config import Settings, get_settings


@dataclass(frozen=True)
class AdIssue:
    code: str
    label: str
    level: str
    reason: str
    confidence: float
    evidence: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "label": self.label,
            "level": self.level,
            "reason": self.reason,
            "confidence": self.confidence,
            "evidence": self.evidence,
        }


@dataclass(frozen=True)
class AdReviewResult:
    status: str
    risk: bool
    risk_level: str
    label: str
    reason: str
    confidence: float
    need_human_review: bool
    missing_materials: list[str] = field(default_factory=list)
    reject_reasons: list[str] = field(default_factory=list)
    issues: list[dict[str, Any]] = field(default_factory=list)


def _value(source: Any, key: str, default: Any = None) -> Any:
    return source.get(key, default) if isinstance(source, dict) else getattr(source, key, default)


def _trim(value: Any) -> str:
    return str(value or "").strip()


def _provided(value: Any) -> bool:
    status = _trim(value).lower()
    return status in {"provided", "approved", "valid", "true", "yes", "1", "已提供", "已通过", "有效"}


def _match_terms(text: str, terms: list[str]) -> list[str]:
    lowered = text.lower()
    matches: list[str] = []
    for term in terms:
        item = term.strip()
        if item and item.lower() in lowered:
            matches.append(item)
    return list(dict.fromkeys(matches))


class AdReviewService:
    """针对广告投放前审核的轻量规则层。"""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def review(self, video: Any, audio_result: Any | None = None) -> AdReviewResult:
        issues: list[AdIssue] = []
        missing = self._missing_materials(video)
        for item in missing:
            issues.append(
                AdIssue(
                    code="missing_material",
                    label="资质缺失",
                    level="manual_review",
                    reason=f"广告投放资料缺失：{item}",
                    confidence=0.84,
                    evidence=item,
                )
            )

        landing_page = _trim(_value(video, "landing_page_url"))
        if landing_page and not self._valid_url(landing_page):
            issues.append(
                AdIssue(
                    code="landing_page_invalid",
                    label="落地页不一致",
                    level="manual_review",
                    reason="落地页 URL 不是合法 http(s) 地址，需人工核验实际投放链路。",
                    confidence=0.82,
                    evidence=landing_page,
                )
            )

        combined_text = self._combined_text(video, audio_result)
        industry_text = " ".join(
            [
                _trim(_value(video, "industry_category")),
                _trim(_value(video, "product_name")),
                _trim(_value(video, "ad_title")),
            ]
        )
        prohibited = _match_terms(industry_text, self.settings.ad_prohibited_industries)
        if prohibited:
            issues.append(
                AdIssue(
                    code="prohibited_industry",
                    label="禁投行业",
                    level="reject",
                    reason=f"命中禁投行业：{'、'.join(prohibited)}。",
                    confidence=0.99,
                    evidence="、".join(prohibited),
                )
            )

        sensitive = _match_terms(industry_text, self.settings.ad_sensitive_industries)
        if sensitive and not _provided(_value(video, "qualification_status")):
            issues.append(
                AdIssue(
                    code="qualification_missing",
                    label="资质缺失",
                    level="manual_review",
                    reason=f"特殊或高风险行业需补充主体/商品资质：{'、'.join(sensitive)}。",
                    confidence=0.88,
                    evidence="、".join(sensitive),
                )
            )

        pre_review = _match_terms(industry_text, self.settings.ad_pre_review_industries)
        if pre_review and not _provided(_value(video, "pre_review_status")):
            issues.append(
                AdIssue(
                    code="pre_review_missing",
                    label="特殊行业前置审查缺失",
                    level="manual_review",
                    reason=f"行业需前置审查证明或批准文件：{'、'.join(pre_review)}。",
                    confidence=0.9,
                    evidence="、".join(pre_review),
                )
            )

        claim_terms = _match_terms(combined_text, self.settings.ad_claim_promise_terms)
        if claim_terms:
            issues.append(
                AdIssue(
                    code="claim_promise",
                    label="功效收益承诺",
                    level="reject",
                    reason=f"广告文案或声音包含明确功效/收益承诺：{'、'.join(claim_terms)}。",
                    confidence=0.94,
                    evidence="、".join(claim_terms),
                )
            )

        absolute_terms = _match_terms(combined_text, self.settings.ad_absolute_terms)
        if absolute_terms:
            issues.append(
                AdIssue(
                    code="absolute_terms",
                    label="绝对化用语",
                    level="reject",
                    reason=f"广告文案或声音包含绝对化表述：{'、'.join(absolute_terms)}。",
                    confidence=0.92,
                    evidence="、".join(absolute_terms),
                )
            )

        price_terms = _match_terms(combined_text, self.settings.ad_price_misleading_terms)
        if price_terms:
            issues.append(
                AdIssue(
                    code="price_misleading",
                    label="价格优惠误导",
                    level="manual_review",
                    reason=f"价格或优惠表述需核验真实条件：{'、'.join(price_terms)}。",
                    confidence=0.82,
                    evidence="、".join(price_terms),
                )
            )

        if not issues:
            return AdReviewResult(
                status="completed",
                risk=False,
                risk_level="pass",
                label="正常",
                reason="广告业务资料完整，未命中广告投放硬性规则。",
                confidence=0.0,
                need_human_review=False,
            )

        top = sorted(issues, key=lambda issue: (issue.level != "reject", -issue.confidence))[0]
        reject_reasons = [issue.reason for issue in issues if issue.level == "reject"]
        manual_reasons = [issue.reason for issue in issues if issue.level != "reject"]
        risk_level = "reject" if reject_reasons else "manual_review"
        return AdReviewResult(
            status="completed",
            risk=True,
            risk_level=risk_level,
            label=top.label,
            reason="；".join(reject_reasons or manual_reasons),
            confidence=max(issue.confidence for issue in issues),
            need_human_review=risk_level == "manual_review",
            missing_materials=missing,
            reject_reasons=reject_reasons,
            issues=[issue.to_dict() for issue in issues],
        )

    def _missing_materials(self, video: Any) -> list[str]:
        if not self.settings.ad_required:
            return []
        required = {
            "广告主 ID": _value(video, "advertiser_id"),
            "商品/服务名称": _value(video, "product_name"),
            "行业类目": _value(video, "industry_category"),
            "落地页 URL": _value(video, "landing_page_url"),
        }
        return [label for label, value in required.items() if not _trim(value)]

    @staticmethod
    def _valid_url(value: str) -> bool:
        parsed = urlparse(value)
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc)

    @staticmethod
    def _combined_text(video: Any, audio_result: Any | None) -> str:
        parts = [
            _value(video, "ad_title"),
            _value(video, "product_name"),
            _value(video, "industry_category"),
            _value(video, "target_audience"),
            _value(video, "landing_page_url"),
            _value(audio_result, "transcript") if audio_result is not None else None,
        ]
        return "\n".join(_trim(part) for part in parts if _trim(part))
