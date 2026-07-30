import { useCallback, useEffect, useState } from "react";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { MediaPlaceholder } from "../components/MediaPlaceholder";
import { RISK_LABEL_OPTIONS } from "../riskLabels";
import { api } from "../services/api";
import type { AuditDetail, RiskLabel } from "../types";

type ManualDecision = "risk" | "pass" | "continue";

function audioSnapshot(detail: AuditDetail): {
  text: string;
  tone: "pass" | "risk" | "manual" | "processing" | "failed" | "neutral";
  score: string;
  label: string;
  transcript: string;
} {
  const audio = detail.audioResult;
  if (!audio) {
    return {
      text: detail.video.hasAudio ? "待审核" : "无音轨",
      tone: detail.video.hasAudio ? "processing" : "neutral",
      score: "-",
      label: "-",
      transcript: detail.video.hasAudio ? "有音轨，但暂无音频审核记录。" : "视频无音轨。",
    };
  }
  if (audio.status === "completed") {
    if (audio.risk) {
      return {
        text: "音频疑似违规",
        tone: "risk",
        score: audio.confidence?.toFixed(2) ?? "-",
        label: audio.label || "-",
        transcript: audio.transcript || "暂无可展示转写文本",
      };
    }
    return {
      text: "音频正常",
      tone: "pass",
      score: audio.confidence?.toFixed(2) ?? "-",
      label: audio.label || "正常",
      transcript: audio.transcript || "暂无可展示转写文本",
    };
  }
  if (audio.status === "failed") {
    return { text: "音频失败", tone: "failed", score: "-", label: "-", transcript: audio.reason };
  }
  if (audio.needHumanReview) {
    return { text: "需要人工复核", tone: "manual", score: "-", label: audio.label || "-", transcript: audio.reason };
  }
  return { text: "音频未审核", tone: "neutral", score: "-", label: "-", transcript: audio.reason || "ASR 未执行。" };
}

function adSnapshot(detail: AuditDetail): {
  text: string;
  tone: "pass" | "risk" | "manual" | "processing" | "failed" | "neutral";
  score: string;
  label: string;
  reason: string;
} {
  const ad = detail.adResult;
  if (!ad) {
    return { text: "广告待审核", tone: "processing", score: "-", label: "-", reason: "暂无广告审核记录。" };
  }
  if (ad.riskLevel === "reject") {
    return {
      text: "广告拒审",
      tone: "risk",
      score: ad.confidence?.toFixed(2) ?? "-",
      label: ad.label || "-",
      reason: ad.reason,
    };
  }
  if (ad.needHumanReview) {
    return {
      text: "广告需人工",
      tone: "manual",
      score: ad.confidence?.toFixed(2) ?? "-",
      label: ad.label || "-",
      reason: ad.reason,
    };
  }
  return {
    text: ad.risk ? "广告疑似风险" : "广告通过",
    tone: ad.risk ? "risk" : "pass",
    score: ad.confidence?.toFixed(2) ?? "-",
    label: ad.label || "正常",
    reason: ad.reason,
  };
}

export function ManualReviewPage() {
  const [detail, setDetail] = useState<AuditDetail | null>(null);
  const [decision, setDecision] = useState<ManualDecision>("risk");
  const [label, setLabel] = useState<RiskLabel>(RISK_LABEL_OPTIONS[0]);
  const [reason, setReason] = useState("画面命中当前违规审核口径，确认违规。");
  const [addToKnowledge, setAddToKnowledge] = useState(true);
  const [markSimilarCaseWrong, setMarkSimilarCaseWrong] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const applyDetail = useCallback((data: AuditDetail | null) => {
    setDetail(data);
    if (data) {
      setLabel(RISK_LABEL_OPTIONS.includes(data.finalResult.label) ? data.finalResult.label : RISK_LABEL_OPTIONS[0]);
      setReason(data.finalResult.reason);
    }
  }, []);

  const loadTask = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getManualReviewTask();
      applyDetail(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "人工复核接口连接失败");
    } finally {
      setLoading(false);
    }
  }, [applyDetail]);

  useEffect(() => {
    let mounted = true;
    setLoading(true);
    setError(null);
    api
      .getManualReviewTask()
      .then((data) => {
        if (!mounted) return;
        applyDetail(data);
      })
      .catch((err) => {
        if (mounted) setError(err instanceof Error ? err.message : "人工复核接口连接失败");
      })
      .finally(() => {
        if (mounted) setLoading(false);
      });
    return () => {
      mounted = false;
    };
  }, [applyDetail]);

  const submit = async () => {
    if (!detail) return;
    setSubmitting(true);
    setMessage(null);
    setError(null);
    try {
      const result = await api.submitManualReview({
        videoId: detail.task.videoId,
        decision,
        label,
        reason,
        addToKnowledge,
        markSimilarCaseWrong,
      });
      setMessage(result.message);
      await loadTask();
    } catch (err) {
      setError(err instanceof Error ? err.message : "复核提交失败");
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) return <div className="loading">正在加载人工复核任务...</div>;
  if (error && !detail) return <div className="loading">{error}</div>;
  if (!detail) {
    return (
      <>
        <div className="loading">暂无待人工复核任务</div>
        {message && <div className="toast">{message}</div>}
      </>
    );
  }
  const audio = audioSnapshot(detail);
  const ad = adSnapshot(detail);

  return (
    <div className="manual-page">
      <Card>
        <h2 className="large-title">人工复核任务 · {detail.task.videoId}</h2>
        <p>自动结果保留用于评估；人工结果覆盖最终结论。</p>
        <div className="toolbar left">
          <Badge tone="manual">置信度低</Badge>
          <Badge tone="manual">证据不足</Badge>
          <Badge tone="qwen">标签不一致</Badge>
        </div>
      </Card>

      <Card title="自动审核快照">
        <div className="toolbar left">
          <Badge tone="manual">manual_review</Badge>
          <Badge tone="qwen">rule_score {detail.finalResult.ruleScore.toFixed(2)}</Badge>
          <Badge tone="processing">
            hit {detail.finalResult.hitFrameCount}/{detail.finalResult.totalFrameCount}
          </Badge>
        </div>
        <p>{detail.finalResult.reason}</p>
      </Card>

      <Card title="广告审核快照">
        <div className="decision-row">
          <div className="decision-score ad-score">{ad.score}</div>
          <Badge tone={ad.tone}>{ad.text}</Badge>
        </div>
        <div className="toolbar left">
          <Badge tone="processing">{detail.adResult?.status || "waiting"}</Badge>
          <Badge tone={ad.label === "正常" ? "pass" : "manual"}>{ad.label}</Badge>
          <Badge tone={detail.adResult?.riskLevel === "reject" ? "risk" : detail.adResult?.riskLevel === "pass" ? "pass" : "manual"}>
            {detail.adResult?.riskLevel || "-"}
          </Badge>
        </div>
        <p>{ad.reason}</p>
        <div className="info-grid compact">
          <Info label="广告主" value={detail.video.advertiserId || "-"} />
          <Info label="商品/服务" value={detail.video.productName || "-"} />
          <Info label="行业" value={detail.video.industryCategory || "-"} />
          <Info label="落地页" value={detail.video.landingPageUrl || "-"} />
        </div>
        {detail.adResult && detail.adResult.issues.length > 0 && (
          <div className="case-list audio-segments">
            {detail.adResult.issues.map((issue, index) => (
              <span key={`${issue.code}-${index}`}>
                {issue.label || "-"} · {issue.reason || "-"}
              </span>
            ))}
          </div>
        )}
      </Card>

      {(detail.video.hasAudio || detail.audioResult) && (
        <Card title="音频审核快照">
          <div className="decision-row">
            <div className="decision-score audio-score">{audio.score}</div>
            <Badge tone={audio.tone}>{audio.text}</Badge>
          </div>
          <div className="toolbar left">
            <Badge tone="processing">{detail.audioResult?.provider || "audio"}</Badge>
            <Badge tone="neutral">{detail.audioResult?.status || "waiting"}</Badge>
            <Badge tone={audio.label === "正常" ? "pass" : "manual"}>{audio.label}</Badge>
          </div>
          <p>{detail.audioResult?.reason || audio.transcript}</p>
          <div className="audio-transcript">{audio.transcript}</div>
          {detail.audioResult && detail.audioResult.evidenceSegments.length > 0 && (
            <div className="case-list audio-segments">
              {detail.audioResult.evidenceSegments.map((segment, index) => (
                <span key={`${segment.keyword}-${index}`}>
                  {segment.keyword || "片段"} · {segment.text}
                </span>
              ))}
            </div>
          )}
        </Card>
      )}

      <Card title="证据与相似案例">
        <div className="review-image-grid">
          {detail.evidenceFrames[0]?.imageUrl ? (
            <img alt="待审核关键帧" className="media-image" src={detail.evidenceFrames[0].imageUrl} />
          ) : (
            <MediaPlaceholder label="待审核关键帧" />
          )}
          {detail.similarCases[0]?.imageUrl ? (
            <img alt="历史相似案例" className="media-image" src={detail.similarCases[0].imageUrl} />
          ) : (
            <MediaPlaceholder label="历史相似案例" />
          )}
        </div>
        <p>
          相似度 {detail.finalResult.maxSimilarity.toFixed(2)} · 标签候选：{detail.finalResult.label} · 证据帧{" "}
          {detail.evidenceFrames.length} 张
        </p>
      </Card>

      <Card title="复核结论">
        <div className="segmented">
          {[
            ["risk", "确认违规"],
            ["pass", "确认正常"],
            ["continue", "继续人工"],
          ].map(([value, text]) => (
            <button
              className={decision === value ? "active" : ""}
              key={value}
              onClick={() => setDecision(value as ManualDecision)}
              type="button"
            >
              {text}
            </button>
          ))}
        </div>

        <label className="form-row">
          违规标签
          <select value={label} onChange={(event) => setLabel(event.target.value as RiskLabel)}>
            {RISK_LABEL_OPTIONS.map((item) => (
              <option key={item} value={item}>
                {item}
              </option>
            ))}
          </select>
        </label>

        <label className="form-row">
          审核原因
          <textarea value={reason} onChange={(event) => setReason(event.target.value)} />
        </label>

        <div className="checkbox-grid">
          <label>
            <input checked={addToKnowledge} onChange={(event) => setAddToKnowledge(event.target.checked)} type="checkbox" />
            将违规证据加入知识库
          </label>
          <label>
            <input checked={markSimilarCaseWrong} onChange={(event) => setMarkSimilarCaseWrong(event.target.checked)} type="checkbox" />
            标记相似案例错误
          </label>
        </div>
      </Card>

      <div className="manual-footer">
        <Button onClick={() => applyDetail(detail)}>取消</Button>
        <Button disabled={submitting} onClick={submit} variant="primary">
          {submitting ? "提交中..." : "提交复核结果"}
        </Button>
      </div>
      {error && <div className="status-message error">{error}</div>}
      {message && <div className="toast">{message}</div>}
    </div>
  );
}

function Info({ label, value }: { label: string; value: string }) {
  return (
    <div className="info-item">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}
