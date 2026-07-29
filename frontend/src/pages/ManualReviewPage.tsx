import { useEffect, useState } from "react";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { MediaPlaceholder } from "../components/MediaPlaceholder";
import { mockApi } from "../services/mockApi";
import type { AuditDetail, RiskLabel } from "../types";

type ManualDecision = "risk" | "pass" | "continue";

export function ManualReviewPage() {
  const [detail, setDetail] = useState<AuditDetail | null>(null);
  const [decision, setDecision] = useState<ManualDecision>("risk");
  const [label, setLabel] = useState<RiskLabel>("赌博");
  const [reason, setReason] = useState("画面出现博彩下注页面和赔率信息，确认违规。");
  const [addToKnowledge, setAddToKnowledge] = useState(true);
  const [markSimilarCaseWrong, setMarkSimilarCaseWrong] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    let mounted = true;
    mockApi.getAuditDetail("audit_task_004").then((data) => {
      if (mounted) setDetail(data);
    });
    return () => {
      mounted = false;
    };
  }, []);

  const submit = async () => {
    if (!detail) return;
    setSubmitting(true);
    const result = await mockApi.submitManualReview({
      videoId: "video_004",
      decision,
      label,
      reason,
      addToKnowledge,
      markSimilarCaseWrong,
    });
    setMessage(result.message);
    setSubmitting(false);
  };

  if (!detail) return <div className="loading">正在加载人工复核任务...</div>;

  return (
    <div className="manual-page">
      <Card>
        <h2 className="large-title">人工复核任务 · video_004</h2>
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
          <Badge tone="qwen">rule_score 0.61</Badge>
          <Badge tone="processing">hit 1/5</Badge>
        </div>
        <p>图片过滤后有效关键帧不足；复核提交时可加入知识库或标记相似案例错误。</p>
      </Card>

      <Card title="证据与相似案例">
        <div className="review-image-grid">
          <MediaPlaceholder label="待审核关键帧" />
          <MediaPlaceholder label="历史相似案例" />
        </div>
        <p>相似度 0.84 · 标签候选：赌博 / 黑产广告 · 清晰度分数 58</p>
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
            <option value="赌博">赌博</option>
            <option value="色情低俗">色情低俗</option>
            <option value="黑产广告">黑产广告</option>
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
        <Button>取消</Button>
        <Button disabled={submitting} onClick={submit} variant="primary">
          {submitting ? "提交中..." : "提交复核结果"}
        </Button>
      </div>
      {message && <div className="toast">{message}</div>}
    </div>
  );
}
