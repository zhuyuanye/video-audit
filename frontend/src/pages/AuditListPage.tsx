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
  reviewing: "reviewing",
  completed: "completed",
  failed: "failed",
  manual_review: "人工复核",
};

export function AuditListPage({ onNavigate, onSelectTask }: AuditListPageProps) {
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [tasks, setTasks] = useState<AuditTask[]>([]);
  const [statusFilter, setStatusFilter] = useState<"all" | TaskStatus>("all");
  const [riskFilter, setRiskFilter] = useState<"all" | "risk" | "pass" | "manual">("all");
  const [labelFilter, setLabelFilter] = useState<"all" | RiskLabel>("all");
  const [createdFrom, setCreatedFrom] = useState("");
  const [createdTo, setCreatedTo] = useState("");
  const [externalVideoId, setExternalVideoId] = useState("");
  const [callbackUrl, setCallbackUrl] = useState("");
  const [forceQwenReview, setForceQwenReview] = useState(false);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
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
        externalVideoId,
        callbackUrl,
        forceQwenReview,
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

      <div className="metric-grid">
        <MetricCard label="今日任务量" value={summary.totalToday} note={`并发处理中 ${summary.processing}`} />
        <MetricCard label="审核完成" value={summary.completed} note="完成率 75.0%" />
        <MetricCard label="疑似违规" value={summary.risk} note="宣传/风尚/低俗/暴恐" />
        <MetricCard label="人工复核" value={summary.manualReview} note="低置信度或证据不足" />
        <MetricCard label="Qwen-VL 调用" value={summary.qwenCalls} note={`平均耗时 ${summary.qwenAverageLatencySeconds}s`} />
      </div>

      <Card className="upload-result">
        <div>
          <h2>上传参数</h2>
          <div className="inline-form-grid">
            <label>
              外部视频 ID
              <input value={externalVideoId} onChange={(event) => setExternalVideoId(event.target.value)} placeholder="可选" />
            </label>
            <label>
              回调 URL
              <input value={callbackUrl} onChange={(event) => setCallbackUrl(event.target.value)} placeholder="https://..." />
            </label>
            <label className="checkbox-row">
              <input checked={forceQwenReview} onChange={(event) => setForceQwenReview(event.target.checked)} type="checkbox" />
              强制 Qwen-VL 复核
            </label>
          </div>
        </div>
        <code>
          task_id: 立即返回
          <br />
          status: pending · 不等待 Worker 完成
        </code>
      </Card>

      <Card>
        <div className="filter-bar">
          <label>
            状态
            <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value as "all" | TaskStatus)}>
              <option value="all">全部</option>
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
