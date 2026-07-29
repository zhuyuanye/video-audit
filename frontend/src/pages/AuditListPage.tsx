import { RefreshCw, Upload } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Badge, riskTone, taskStatusTone } from "../components/Badge";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { MetricCard } from "../components/MetricCard";
import { mockApi } from "../services/mockApi";
import type { AuditTask, DashboardSummary, TaskStatus, ViewKey } from "../types";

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
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let mounted = true;
    mockApi.getAuditDashboard().then((data) => {
      if (!mounted) return;
      setSummary(data.summary);
      setTasks(data.tasks);
      setLoading(false);
    });
    return () => {
      mounted = false;
    };
  }, []);

  const filteredTasks = useMemo(() => {
    return tasks.filter((task) => {
      const statusOk = statusFilter === "all" || task.status === statusFilter;
      const riskOk =
        riskFilter === "all" ||
        (riskFilter === "risk" && task.risk === true) ||
        (riskFilter === "pass" && task.risk === false) ||
        (riskFilter === "manual" && task.needHumanReview);
      return statusOk && riskOk;
    });
  }, [riskFilter, statusFilter, tasks]);

  const openDetail = (taskId: string) => {
    onSelectTask(taskId);
    onNavigate("audit-detail");
  };

  if (loading || !summary) return <div className="loading">正在加载审核任务...</div>;

  return (
    <>
      <section className="hero-panel">
        <div>
          <h2>视频审核列表</h2>
          <p>上传视频后立即创建异步审核任务；列表用于查询状态、结果、错误和人工复核需求。</p>
        </div>
        <div className="toolbar">
          <Button>批量导入知识库</Button>
          <Button variant="primary" icon={<Upload size={16} />}>
            上传审核视频
          </Button>
        </div>
      </section>

      <div className="metric-grid">
        <MetricCard label="今日任务量" value={summary.totalToday} note={`并发处理中 ${summary.processing}`} />
        <MetricCard label="审核完成" value={summary.completed} note="完成率 75.0%" />
        <MetricCard label="疑似违规" value={summary.risk} note="赌博/色情低俗/黑产广告" />
        <MetricCard label="人工复核" value={summary.manualReview} note="低置信度或证据不足" />
        <MetricCard label="Qwen-VL 调用" value={summary.qwenCalls} note={`平均耗时 ${summary.qwenAverageLatencySeconds}s`} />
      </div>

      <Card className="upload-result">
        <div>
          <h2>上传成功立即返回 task_id</h2>
          <p>接口返回 task_id、video_id 和 status: pending，不等待抽帧、检索或 Qwen-VL 复核完成。</p>
        </div>
        <code>
          task_id: audit_task_001
          <br />
          video_id: video_001 · status: pending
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
          <button type="button" className="btn btn-primary">
            查询
          </button>
          <button type="button" className="icon-action" aria-label="刷新 mock 数据">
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
                      <button type="button" className="link-button">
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
