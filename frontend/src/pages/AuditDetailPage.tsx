import { RotateCcw, UserCheck } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Badge, taskStatusTone } from "../components/Badge";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { MediaPlaceholder } from "../components/MediaPlaceholder";
import { ProgressBar } from "../components/ProgressBar";
import { api } from "../services/api";
import type { AuditDetail, ViewKey } from "../types";

interface AuditDetailPageProps {
  taskId: string;
  onNavigate: (view: ViewKey) => void;
}

export function AuditDetailPage({ taskId, onNavigate }: AuditDetailPageProps) {
  const [detail, setDetail] = useState<AuditDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [selectedStep, setSelectedStep] = useState("reviewing");
  const [working, setWorking] = useState(false);

  const applyDetail = useCallback((data: AuditDetail) => {
    setDetail(data);
    const retryable = data.steps.filter((step) => !["pending", "completed"].includes(step.name));
    const current = data.task.currentStep || "reviewing";
    setSelectedStep(retryable.some((step) => step.name === current) ? current : retryable[retryable.length - 1]?.name || "reviewing");
  }, []);

  const loadDetail = useCallback(async () => {
    setDetail(null);
    setError(null);
    try {
      const data = await api.getAuditDetail(taskId);
      applyDetail(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "详情接口连接失败");
    }
  }, [applyDetail, taskId]);

  useEffect(() => {
    let mounted = true;
    setDetail(null);
    setError(null);
    api
      .getAuditDetail(taskId)
      .then((data) => {
        if (mounted) applyDetail(data);
      })
      .catch((err) => {
        if (mounted) setError(err instanceof Error ? err.message : "详情接口连接失败");
      });
    return () => {
      mounted = false;
    };
  }, [applyDetail, taskId]);

  const retrySelectedStep = async () => {
    if (!detail) return;
    setWorking(true);
    setMessage(null);
    setError(null);
    try {
      await api.retryTaskStep(detail.task.taskId, selectedStep);
      setMessage(`步骤 ${selectedStep} 已重新入队`);
      await loadDetail();
    } catch (err) {
      setError(err instanceof Error ? err.message : "步骤重试失败");
    } finally {
      setWorking(false);
    }
  };

  const enterManualReview = async () => {
    if (!detail) return;
    setWorking(true);
    setMessage(null);
    setError(null);
    try {
      await api.requestManualReview(detail.task.videoId);
      onNavigate("manual-review");
    } catch (err) {
      setError(err instanceof Error ? err.message : "人工复核创建失败");
    } finally {
      setWorking(false);
    }
  };

  if (error && !detail) return <div className="loading">{error}</div>;
  if (!detail) return <div className="loading">正在加载审核详情...</div>;
  const retryableSteps = detail.steps.filter((step) => !["pending", "completed"].includes(step.name));
  const audioReviewed = detail.audioResult?.status === "completed";
  const audioBadgeText = detail.audioResult
    ? detail.audioResult.risk
      ? "音频疑似违规"
      : detail.audioResult.needHumanReview
        ? "需要人工复核"
        : audioReviewed
          ? "音频正常"
          : "音频未审核"
    : "";
  const audioBadgeTone = detail.audioResult?.risk
    ? "risk"
    : detail.audioResult?.needHumanReview
      ? "manual"
      : audioReviewed
        ? "pass"
        : "neutral";
  const adReviewed = detail.adResult?.status === "completed";
  const adBadgeText = detail.adResult
    ? detail.adResult.riskLevel === "reject"
      ? "广告拒审"
      : detail.adResult.needHumanReview
        ? "广告需人工"
        : adReviewed
          ? "广告通过"
          : "广告未审核"
    : "广告未审核";
  const adBadgeTone = detail.adResult?.riskLevel === "reject"
    ? "risk"
    : detail.adResult?.needHumanReview
      ? "manual"
      : detail.adResult?.risk
        ? "risk"
        : adReviewed
          ? "pass"
          : "neutral";

  return (
    <>
      <section className="hero-panel">
        <div>
          <div className="title-with-badges">
            <h2>
              {detail.task.videoId} · {detail.task.filename}
            </h2>
            <Badge tone={taskStatusTone(detail.task.status)}>{detail.task.status}</Badge>
            <Badge tone={detail.finalResult.decisionSource === "qwen_vl" ? "qwen" : "processing"}>{detail.finalResult.decisionSource}</Badge>
          </div>
          <p>
            {detail.task.durationSeconds ?? "-"}s · {detail.video.width || "-"}×{detail.video.height || "-"} · {detail.video.codec} ·{" "}
            {detail.finalResult.totalFrameCount} 张关键帧 · task_id {detail.task.taskId}
          </p>
        </div>
        <div className="toolbar">
          <select value={selectedStep} onChange={(event) => setSelectedStep(event.target.value)}>
            {retryableSteps.map((step) => (
              <option key={step.name} value={step.name}>
                {step.label}
              </option>
            ))}
          </select>
          <Button disabled={working} icon={<RotateCcw size={16} />} onClick={() => void retrySelectedStep()}>
            重试指定步骤
          </Button>
          <Button disabled={working} variant="primary" icon={<UserCheck size={16} />} onClick={() => void enterManualReview()}>
            进入人工复核
          </Button>
        </div>
      </section>
      {(message || error) && <div className={`status-message ${error ? "error" : ""}`}>{error || message}</div>}

      <div className="detail-main-grid">
        <Card className="video-card">
          {detail.video.videoUrl ? (
            <video className="media-video-player" controls preload="metadata" src={detail.video.videoUrl} />
          ) : (
            <MediaPlaceholder variant="video" label="原视频播放器" />
          )}
          <div className="info-grid compact">
            <Info label="时长" value={detail.task.durationSeconds ? `${detail.task.durationSeconds}s` : "-"} />
            <Info label="分辨率" value={detail.video.width && detail.video.height ? `${detail.video.width}×${detail.video.height}` : "-"} />
            <Info label="帧率" value={detail.video.frameRate} />
            <Info label="文件大小" value={`${detail.video.fileSizeMb}MB`} />
            <Info label="外部 ID" value={detail.video.externalVideoId || detail.task.externalVideoId || "-"} />
            <Info label="强制复核" value={detail.task.forceQwenReview ? "是" : "否"} />
            <Info label="商品/服务" value={detail.video.productName || "-"} />
            <Info label="行业类目" value={detail.video.industryCategory || "-"} />
          </div>
        </Card>

        <Card title="最终审核结论">
          <div className="decision-row">
            <div className="decision-score">置信度 {detail.finalResult.confidence.toFixed(2)}</div>
            <Badge tone={detail.finalResult.risk ? "risk" : "pass"}>{detail.finalResult.risk ? "疑似违规" : "正常"}</Badge>
          </div>
          <div className="toolbar left">
            <Badge tone="qwen">decision_source: {detail.finalResult.decisionSource}</Badge>
            <Badge tone={detail.finalResult.needHumanReview ? "manual" : "pass"}>
              {detail.finalResult.needHumanReview ? "需要人工复核" : "无需人工复核"}
            </Badge>
          </div>
          <p>{detail.finalResult.reason}</p>
          <div className="info-grid">
            <Info label="命中帧" value={`${detail.finalResult.hitFrameCount} / ${detail.finalResult.totalFrameCount}`} />
            <Info label="最高相似度" value={detail.finalResult.maxSimilarity.toFixed(2)} />
            <Info label="候选标签" value={detail.finalResult.label} />
            <Info label="规则聚合分" value={detail.finalResult.ruleScore.toFixed(2)} />
          </div>
          <div className="qwen-box">
            <strong>Qwen-VL 判断依据</strong>
            <span>
              {detail.qwenResult.evidence.join("；")} · prompt {detail.qwenResult.promptVersion} · {detail.qwenResult.latencyMs}ms
            </span>
          </div>
        </Card>
      </div>

      <Card title="广告投放审核">
        <div className="decision-row">
          <div className="decision-score ad-score">
            {detail.adResult?.confidence === null || detail.adResult?.confidence === undefined ? "-" : detail.adResult.confidence.toFixed(2)}
          </div>
          <Badge tone={adBadgeTone}>{adBadgeText}</Badge>
        </div>
        <div className="toolbar left">
          <Badge tone="processing">{detail.adResult?.status || "waiting"}</Badge>
          <Badge tone={detail.adResult?.riskLevel === "pass" ? "pass" : detail.adResult?.riskLevel === "reject" ? "risk" : "manual"}>
            {detail.adResult?.riskLevel || "-"}
          </Badge>
          <Badge tone={detail.adResult?.label === "正常" ? "pass" : "manual"}>{detail.adResult?.label || "-"}</Badge>
        </div>
        <p>{detail.adResult?.reason || "暂无广告业务审核结果。"}</p>
        <div className="info-grid">
          <Info label="广告主 ID" value={detail.video.advertiserId || "-"} />
          <Info label="广告标题" value={detail.video.adTitle || "-"} />
          <Info label="投放人群" value={detail.video.targetAudience || "-"} />
          <Info label="主体/商品资质" value={detail.video.qualificationStatus || "-"} />
          <Info label="前置审查" value={detail.video.preReviewStatus || "-"} />
          <Info label="落地页" value={detail.video.landingPageUrl || "-"} />
        </div>
        {detail.adResult && (detail.adResult.missingMaterials.length > 0 || detail.adResult.rejectReasons.length > 0) && (
          <div className="case-list audio-segments">
            {[...detail.adResult.missingMaterials, ...detail.adResult.rejectReasons].map((item) => (
              <span key={item}>{item}</span>
            ))}
          </div>
        )}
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

      {detail.audioResult && (
        <Card title="音频审核">
          <div className="decision-row">
            <div className="decision-score audio-score">
              {!audioReviewed || detail.audioResult.confidence === null ? "-" : detail.audioResult.confidence.toFixed(2)}
            </div>
            <Badge tone={audioBadgeTone}>{audioBadgeText}</Badge>
          </div>
          <div className="toolbar left">
            <Badge tone="processing">{detail.audioResult.provider}</Badge>
            <Badge tone="neutral">{detail.audioResult.status}</Badge>
            <Badge tone={audioReviewed && detail.audioResult.label === "正常" ? "pass" : "manual"}>
              {audioReviewed ? detail.audioResult.label || "-" : "未审核"}
            </Badge>
          </div>
          <p>{detail.audioResult.reason}</p>
          <div className="audio-transcript">
            {audioReviewed ? detail.audioResult.transcript || "暂无可展示转写文本" : "ASR 未执行，暂无可展示转写文本"}
          </div>
          {detail.audioResult.evidenceSegments.length > 0 && (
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

      <div className="detail-secondary-grid">
        <Card title="关键证据帧（1～3 张）">
          <div className="evidence-grid">
            {detail.evidenceFrames.map((frame) => (
              <article className="evidence-card" key={frame.frameId}>
                {frame.imageUrl ? (
                  <img alt={`${frame.timestamp}s 证据画面`} className="media-image" src={frame.imageUrl} />
                ) : (
                  <MediaPlaceholder label={`${frame.timestamp}s 证据画面`} />
                )}
                <strong>
                  Frame {String(frame.frameId).padStart(3, "0")} · {frame.timestamp}s
                </strong>
                <p>相似度 {frame.similarity.toFixed(2)} · 命中 {frame.hitLabel}</p>
                <span>相似案例 {frame.similarCaseId}</span>
              </article>
            ))}
          </div>
        </Card>

        <Card title="候选标签聚合">
          {detail.aggregation.map((item, index) => (
            <ProgressBar
              key={item.label}
              label={item.label}
              value={item.score}
              tone={index === 0 ? "risk" : index === 1 ? "manual" : "processing"}
            />
          ))}
          <h3 className="small-heading">每帧 TopK 相似案例摘要</h3>
          <div className="case-list">
            {detail.similarCases.map((item) => (
              <span key={item.sourceId}>
                {item.sourceId} · {item.label} · {item.similarity.toFixed(2)}
              </span>
            ))}
          </div>
        </Card>
      </div>

      <Card>
        <div className="task-timeline">
          {detail.steps.map((step) => (
            <div className={`task-step step-${step.state}`} key={step.name}>
              <Badge tone={step.state === "done" ? "pass" : step.state === "current" ? "qwen" : "processing"}>
                {step.state === "done" ? "已完成" : step.state === "current" ? "当前" : "待完成"}
              </Badge>
              <strong>{step.name}</strong>
              <span>{step.durationSeconds === undefined ? "-" : `${step.durationSeconds}s`}</span>
            </div>
          ))}
        </div>
      </Card>
    </>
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
