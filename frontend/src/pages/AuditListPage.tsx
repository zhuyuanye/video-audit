import { RefreshCw, Upload } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Badge, riskTone, taskStatusTone } from "../components/Badge";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { MetricCard } from "../components/MetricCard";
import { DEFAULT_RISK_LABELS } from "../riskLabels";
import { api } from "../services/api";
import type { AuditTask, DashboardSummary, RiskLabel, TaskStatus, ViewKey } from "../types";

interface AuditListPageProps {
  onNavigate: (view: ViewKey) => void;
  onSelectTask: (taskId: string) => void;
}

const statusLabels: Record<TaskStatus, string> = {
  pending: "pending",
  probing: "probing",
  extracting: "extracting",
  embedding: "embedding",
  searching: "searching",
  aggregating: "aggregating",
  audio_reviewing: "音频审核",
  reviewing: "reviewing",
  completed: "completed",
  failed: "failed",
  manual_review: "人工复核",
};

function audioStatusBadge(task: AuditTask): { text: string; tone: "pass" | "risk" | "manual" | "processing" | "failed" | "neutral" } {
  if (task.hasAudio === false) return { text: "无音轨", tone: "neutral" };
  if (task.status === "audio_reviewing" || task.currentStep === "audio_review") return { text: "审核中", tone: "processing" };
  if (task.audioStatus === "completed") {
    if (task.audioRisk) return { text: "音频违规", tone: "risk" };
    if (task.audioNeedHumanReview) return { text: "人工复核", tone: "manual" };
    return { text: "已审核", tone: "pass" };
  }
  if (task.audioStatus === "failed") return { text: "失败", tone: "failed" };
  if (task.audioStatus === "skipped" || task.audioStatus === "disabled") return { text: "未审核", tone: "neutral" };
  return { text: task.hasAudio ? "待审核" : "-", tone: "neutral" };
}

function needsAudioReview(task: AuditTask): boolean {
  return task.hasAudio === true && task.audioStatus !== "completed" && task.status !== "audio_reviewing";
}

function adStatusBadge(task: AuditTask): { text: string; tone: "pass" | "risk" | "manual" | "processing" | "failed" | "neutral" } {
  if (task.currentStep === "ad_review") return { text: "审核中", tone: "processing" };
  if (task.adStatus === "completed") {
    if (task.adRiskLevel === "reject") return { text: task.adLabel || "广告拒审", tone: "risk" };
    if (task.adNeedHumanReview) return { text: "人工复核", tone: "manual" };
    if (task.adRisk) return { text: task.adLabel || "广告风险", tone: "risk" };
    return { text: "已通过", tone: "pass" };
  }
  if (task.adStatus === "failed") return { text: "失败", tone: "failed" };
  if (task.adStatus === "skipped" || task.adStatus === "disabled") return { text: "未启用", tone: "neutral" };
  return { text: "待审核", tone: "neutral" };
}

export function AuditListPage({ onNavigate, onSelectTask }: AuditListPageProps) {
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [tasks, setTasks] = useState<AuditTask[]>([]);
  const [statusFilter, setStatusFilter] = useState<"all" | TaskStatus>("all");
  const [riskFilter, setRiskFilter] = useState<"all" | "risk" | "pass" | "manual">("all");
  const [labelFilter, setLabelFilter] = useState<"all" | RiskLabel>("all");
  const [createdFrom, setCreatedFrom] = useState("");
  const [createdTo, setCreatedTo] = useState("");
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [adForm, setAdForm] = useState({
    advertiserId: "",
    productName: "",
    industryCategory: "",
    landingPageUrl: "",
    targetAudience: "",
    adTitle: "",
    qualificationStatus: "missing",
    preReviewStatus: "missing",
  });
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const loadDashboard = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getAuditDashboard({
        status: statusFilter,
        risk: riskFilter === "risk" ? true : riskFilter === "pass" ? false : null,
        manualReview: riskFilter === "manual" ? true : null,
        label: labelFilter,
        createdFrom: createdFrom ? `${createdFrom}T00:00:00` : undefined,
        createdTo: createdTo ? `${createdTo}T23:59:59` : undefined,
      });
      setSummary(data.summary);
      setTasks(data.tasks);
    } catch (err) {
      setError(err instanceof Error ? err.message : "后端接口连接失败");
    } finally {
      setLoading(false);
    }
  }, [createdFrom, createdTo, labelFilter, riskFilter, statusFilter]);

  useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  const filteredTasks = useMemo(() => {
    return tasks;
  }, [tasks]);
  const completionRate = summary && summary.totalToday > 0 ? `${Math.round((summary.completed / summary.totalToday) * 100)}%` : "-";
  const audioCompleted = tasks.filter((task) => task.audioStatus === "completed").length;
  const audioIncomplete = tasks.filter(needsAudioReview).length;
  const adCompleted = tasks.filter((task) => task.adStatus === "completed").length;
  const adManual = tasks.filter((task) => task.adNeedHumanReview).length;

  const openDetail = (taskId: string) => {
    onSelectTask(taskId);
    onNavigate("audit-detail");
  };

  const uploadVideo = async (file: File) => {
    setUploading(true);
    setMessage(null);
    setError(null);
    try {
      const result = await api.uploadAuditVideo({
        file,
        forceQwenReview: false,
        advertiserId: adForm.advertiserId.trim(),
        productName: adForm.productName.trim(),
        industryCategory: adForm.industryCategory.trim(),
        landingPageUrl: adForm.landingPageUrl.trim(),
        targetAudience: adForm.targetAudience.trim(),
        adTitle: adForm.adTitle.trim(),
        qualificationStatus: adForm.qualificationStatus,
        preReviewStatus: adForm.preReviewStatus,
      });
      setMessage(`已创建任务 ${result.taskId}，视频 ${result.videoId}`);
      await loadDashboard();
    } catch (err) {
      setError(err instanceof Error ? err.message : "上传失败");
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const retryTask = async (taskId: string) => {
    setMessage(null);
    setError(null);
    try {
      await api.retryTask(taskId);
      setMessage(`任务 ${taskId} 已重新入队`);
      await loadDashboard();
    } catch (err) {
      setError(err instanceof Error ? err.message : "重试失败");
    }
  };

  const retryAudio = async (taskId: string) => {
    setMessage(null);
    setError(null);
    try {
      await api.retryTaskStep(taskId, "audio_review");
      setMessage(`任务 ${taskId} 已进入音频补审`);
      await loadDashboard();
    } catch (err) {
      setError(err instanceof Error ? err.message : "音频补审失败");
    }
  };

  if (loading) return <div className="loading">正在加载审核任务...</div>;
  if (!summary) return <div className="loading">{error || "暂无审核任务数据"}</div>;

  return (
    <>
      <section className="hero-panel">
        <div>
          <h2>视频审核列表</h2>
          <p>上传视频后立即创建异步审核任务；列表用于查询状态、结果、错误和人工复核需求。</p>
        </div>
        <div className="toolbar">
          <Button onClick={() => onNavigate("knowledge")}>批量导入知识库</Button>
          <Button disabled={uploading} onClick={() => fileInputRef.current?.click()} variant="primary" icon={<Upload size={16} />}>
            {uploading ? "上传中..." : "上传审核视频"}
          </Button>
          <input
            ref={fileInputRef}
            type="file"
            accept="video/mp4,video/quicktime,video/x-msvideo,video/x-matroska,video/webm"
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) void uploadVideo(file);
            }}
            hidden
          />
        </div>
      </section>

      {(message || error) && <div className={`status-message ${error ? "error" : ""}`}>{error || message}</div>}

      <Card title="广告投放信息">
        <div className="inline-form-grid ad-upload-grid">
          <label>
            广告主 ID
            <input value={adForm.advertiserId} onChange={(event) => setAdForm({ ...adForm, advertiserId: event.target.value })} />
          </label>
          <label>
            商品/服务
            <input value={adForm.productName} onChange={(event) => setAdForm({ ...adForm, productName: event.target.value })} />
          </label>
          <label>
            行业类目
            <input placeholder="如 医疗/食品/金融" value={adForm.industryCategory} onChange={(event) => setAdForm({ ...adForm, industryCategory: event.target.value })} />
          </label>
          <label>
            落地页 URL
            <input value={adForm.landingPageUrl} onChange={(event) => setAdForm({ ...adForm, landingPageUrl: event.target.value })} />
          </label>
          <label>
            投放人群
            <input placeholder="如 成人/未成年人/通用" value={adForm.targetAudience} onChange={(event) => setAdForm({ ...adForm, targetAudience: event.target.value })} />
          </label>
          <label>
            广告标题
            <input value={adForm.adTitle} onChange={(event) => setAdForm({ ...adForm, adTitle: event.target.value })} />
          </label>
          <label>
            主体/商品资质
            <select value={adForm.qualificationStatus} onChange={(event) => setAdForm({ ...adForm, qualificationStatus: event.target.value })}>
              <option value="provided">已提供</option>
              <option value="missing">缺失</option>
              <option value="not_required">无需</option>
            </select>
          </label>
          <label>
            前置审查
            <select value={adForm.preReviewStatus} onChange={(event) => setAdForm({ ...adForm, preReviewStatus: event.target.value })}>
              <option value="provided">已提供</option>
              <option value="missing">缺失</option>
              <option value="not_required">无需</option>
            </select>
          </label>
        </div>
      </Card>

      <div className="metric-grid">
        <MetricCard label="今日任务量" value={summary.totalToday} note={`并发处理中 ${summary.processing}`} />
        <MetricCard label="审核完成" value={summary.completed} note={`完成率 ${completionRate}`} />
        <MetricCard label="疑似违规" value={summary.risk} note="宣传/风尚/低俗/暴恐" />
        <MetricCard label="人工复核" value={summary.manualReview} note="低置信度或证据不足" />
        <MetricCard label="Qwen-VL 调用" value={summary.qwenCalls} note={`平均耗时 ${summary.qwenAverageLatencySeconds}s`} />
        <MetricCard label="音频审核" value={audioCompleted} note={`未完成 ${audioIncomplete}`} />
        <MetricCard label="广告审核" value={adCompleted} note={`待人工 ${adManual}`} />
      </div>

      <Card>
        <div className="filter-bar">
          <label>
            状态
            <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value as "all" | TaskStatus)}>
              <option value="all">全部</option>
              <option value="audio_reviewing">音频审核</option>
              <option value="reviewing">reviewing</option>
              <option value="completed">completed</option>
              <option value="failed">failed</option>
              <option value="manual_review">人工复核</option>
            </select>
          </label>
          <label>
            是否违规
            <select value={riskFilter} onChange={(event) => setRiskFilter(event.target.value as typeof riskFilter)}>
              <option value="all">全部</option>
              <option value="risk">违规</option>
              <option value="pass">正常</option>
              <option value="manual">人工复核</option>
            </select>
          </label>
          <label>
            违规标签
            <select value={labelFilter} onChange={(event) => setLabelFilter(event.target.value as "all" | RiskLabel)}>
              <option value="all">全部</option>
              {DEFAULT_RISK_LABELS.map((label) => (
                <option key={label} value={label}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label>
            开始日期
            <input type="date" value={createdFrom} onChange={(event) => setCreatedFrom(event.target.value)} />
          </label>
          <label>
            结束日期
            <input type="date" value={createdTo} onChange={(event) => setCreatedTo(event.target.value)} />
          </label>
          <button type="button" className="btn btn-primary" onClick={() => void loadDashboard()}>
            查询
          </button>
          <button type="button" className="icon-action" aria-label="刷新任务数据" onClick={() => void loadDashboard()}>
            <RefreshCw size={16} />
          </button>
        </div>
      </Card>

      <Card noPadding>
        <div className="table-wrap">
          <table className="data-table audit-table">
            <thead>
              <tr>
                <th>视频 ID</th>
                <th>文件名</th>
                <th>时长</th>
                <th>任务状态</th>
                <th>音频审核</th>
                <th>广告审核</th>
                <th>是否违规</th>
                <th>违规标签</th>
                <th>置信度</th>
                <th>人工复核</th>
                <th>创建时间</th>
                <th>耗时</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {filteredTasks.map((task) => (
                <tr key={task.taskId}>
                  <td>{task.videoId}</td>
                  <td>{task.filename}</td>
                  <td>{task.durationSeconds ? `${task.durationSeconds}s` : "-"}</td>
                  <td>
                    <Badge tone={taskStatusTone(task.status)}>{statusLabels[task.status]}</Badge>
                  </td>
                  <td>
                    {(() => {
                      const audio = audioStatusBadge(task);
                      return <Badge tone={audio.tone}>{audio.text}</Badge>;
                    })()}
                  </td>
                  <td>
                    {(() => {
                      const ad = adStatusBadge(task);
                      return <Badge tone={ad.tone}>{ad.text}</Badge>;
                    })()}
                  </td>
                  <td>
                    <Badge tone={riskTone(task.risk)}>{task.risk === null ? "-" : task.risk ? "是" : "否"}</Badge>
                  </td>
                  <td>{task.label}</td>
                  <td>{task.confidence?.toFixed(2) ?? "-"}</td>
                  <td>
                    <Badge tone={task.needHumanReview ? "manual" : "pass"}>{task.needHumanReview ? "是" : "否"}</Badge>
                  </td>
                  <td>{task.createdAt}</td>
                  <td>{task.durationMs ? `${Math.round(task.durationMs / 1000)}s` : "-"}</td>
                  <td>
                    <div className="row-actions">
                      {needsAudioReview(task) && (
                        <button type="button" className="link-button" onClick={() => void retryAudio(task.taskId)}>
                          补审音频
                        </button>
                      )}
                      {task.status === "manual_review" ? (
                        <button type="button" className="link-button" onClick={() => onNavigate("manual-review")}>
                          复核
                        </button>
                      ) : task.status === "failed" ? (
                        <button type="button" className="link-button" onClick={() => void retryTask(task.taskId)}>
                          重试
                        </button>
                      ) : (
                        <button type="button" className="link-button" onClick={() => openDetail(task.taskId)}>
                          查看详情
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  );
}
