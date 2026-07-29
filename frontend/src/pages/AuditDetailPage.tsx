import { RotateCcw, UserCheck } from "lucide-react";
import { useEffect, useState } from "react";
import { Badge, taskStatusTone } from "../components/Badge";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { MediaPlaceholder } from "../components/MediaPlaceholder";
import { ProgressBar } from "../components/ProgressBar";
import { mockApi } from "../services/mockApi";
import type { AuditDetail, ViewKey } from "../types";

interface AuditDetailPageProps {
  taskId: string;
  onNavigate: (view: ViewKey) => void;
}

export function AuditDetailPage({ taskId, onNavigate }: AuditDetailPageProps) {
  const [detail, setDetail] = useState<AuditDetail | null>(null);

  useEffect(() => {
    let mounted = true;
    mockApi.getAuditDetail(taskId).then((data) => {
      if (mounted) setDetail(data);
    });
    return () => {
      mounted = false;
    };
  }, [taskId]);

  if (!detail) return <div className="loading">正在加载审核详情...</div>;

  return (
    <>
      <section className="hero-panel">
        <div>
          <div className="title-with-badges">
            <h2>
              {detail.task.videoId} · {detail.task.filename}
            </h2>
            <Badge tone={taskStatusTone(detail.task.status)}>{detail.task.status}</Badge>
            <Badge tone="qwen">Qwen-VL 复核中</Badge>
          </div>
          <p>
            {detail.task.durationSeconds}s · {detail.video.width}×{detail.video.height} · {detail.video.codec} ·{" "}
            {detail.finalResult.totalFrameCount} 张关键帧 · task_id {detail.task.taskId}
          </p>
        </div>
        <div className="toolbar">
          <Button icon={<RotateCcw size={16} />}>重试指定步骤</Button>
          <Button variant="primary" icon={<UserCheck size={16} />} onClick={() => onNavigate("manual-review")}>
            进入人工复核
          </Button>
        </div>
      </section>

      <div className="detail-main-grid">
        <Card className="video-card">
          <MediaPlaceholder variant="video" label="原视频播放器 · 定位到证据帧 12.5s" />
          <div className="info-grid compact">
            <Info label="时长" value={`${detail.task.durationSeconds}s`} />
            <Info label="分辨率" value={`${detail.video.width}×${detail.video.height}`} />
            <Info label="帧率" value={detail.video.frameRate} />
            <Info label="文件大小" value={`${detail.video.fileSizeMb}MB`} />
          </div>
        </Card>

        <Card title="最终审核结论">
          <div className="decision-row">
            <div className="decision-score">置信度 {detail.finalResult.confidence.toFixed(2)}</div>
            <Badge tone="risk">疑似违规</Badge>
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
            <span>{detail.qwenResult.evidence.join("；")}。</span>
          </div>
        </Card>
      </div>

      <div className="detail-secondary-grid">
        <Card title="关键证据帧（1～3 张）">
          <div className="evidence-grid">
            {detail.evidenceFrames.map((frame) => (
              <article className="evidence-card" key={frame.frameId}>
                <MediaPlaceholder label={`${frame.timestamp}s 证据画面`} />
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
