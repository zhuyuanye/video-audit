import { ImagePlus, Search, Trash2, UploadCloud } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Badge, knowledgeStatusTone } from "../components/Badge";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { MediaPlaceholder } from "../components/MediaPlaceholder";
import { MetricCard } from "../components/MetricCard";
import { RISK_LABEL_OPTIONS } from "../riskLabels";
import { api } from "../services/api";
import type { KnowledgeItem, KnowledgeStatus, KnowledgeSummary, RiskLabel } from "../types";

const videoExtensions = new Set(["mp4", "mov", "mkv", "avi", "webm"]);

function guessSourceType(file: File): "image" | "video" {
  const extension = file.name.split(".").pop()?.toLowerCase() || "";
  return file.type.startsWith("video/") || videoExtensions.has(extension) ? "video" : "image";
}

export function KnowledgePage() {
  const [summary, setSummary] = useState<KnowledgeSummary | null>(null);
  const [items, setItems] = useState<KnowledgeItem[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [labelFilter, setLabelFilter] = useState<"all" | RiskLabel>("all");
  const [statusFilter, setStatusFilter] = useState<"all" | KnowledgeStatus>("all");
  const [sourceTypeFilter, setSourceTypeFilter] = useState<"all" | "image" | "video">("all");
  const [sourceIdFilter, setSourceIdFilter] = useState("");
  const [uploadLabel, setUploadLabel] = useState<RiskLabel>(RISK_LABEL_OPTIONS[0]);
  const [uploadReason, setUploadReason] = useState("人工维护的历史违规证据。");
  const [externalSourceId, setExternalSourceId] = useState("");
  const [enabled, setEnabled] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const imageInputRef = useRef<HTMLInputElement | null>(null);
  const videoInputRef = useRef<HTMLInputElement | null>(null);
  const bulkInputRef = useRef<HTMLInputElement | null>(null);

  const loadKnowledge = useCallback(async () => {
    setError(null);
    try {
      const data = await api.getKnowledge({
        label: labelFilter,
        status: statusFilter,
        sourceType: sourceTypeFilter,
        sourceId: sourceIdFilter.trim() || undefined,
      });
      setSummary(data.summary);
      setItems(data.items);
      setSelectedId((current) => (data.items.some((item) => item.sourceId === current) ? current : data.items[0]?.sourceId || ""));
    } catch (err) {
      setError(err instanceof Error ? err.message : "知识库接口连接失败");
    }
  }, [labelFilter, sourceIdFilter, sourceTypeFilter, statusFilter]);

  useEffect(() => {
    void loadKnowledge();
  }, [loadKnowledge]);

  const selected = useMemo(() => items.find((item) => item.sourceId === selectedId) ?? items[0], [items, selectedId]);

  const uploadFiles = async (files: FileList | null, explicitType?: "image" | "video") => {
    if (!files?.length) return;
    if (!uploadReason.trim()) {
      setError("请填写入库原因");
      return;
    }
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const uploaded: string[] = [];
      for (const file of Array.from(files)) {
        const sourceType = explicitType ?? guessSourceType(file);
        const result = await api.uploadKnowledge({
          file,
          sourceType,
          label: uploadLabel,
          reason: uploadReason.trim(),
          externalSourceId: externalSourceId.trim() || undefined,
          enabled,
        });
        uploaded.push(result.sourceId);
      }
      setMessage(`已提交 ${uploaded.length} 个素材入库`);
      await loadKnowledge();
    } catch (err) {
      setError(err instanceof Error ? err.message : "知识库上传失败");
    } finally {
      setBusy(false);
      if (imageInputRef.current) imageInputRef.current.value = "";
      if (videoInputRef.current) videoInputRef.current.value = "";
      if (bulkInputRef.current) bulkInputRef.current.value = "";
    }
  };

  const toggleSelected = async () => {
    if (!selected) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await api.updateKnowledgeItem(selected.sourceId, !selected.enabled);
      setMessage(`${selected.sourceId} 已提交${selected.enabled ? "禁用" : "启用"}任务`);
      await loadKnowledge();
    } catch (err) {
      setError(err instanceof Error ? err.message : "知识库更新失败");
    } finally {
      setBusy(false);
    }
  };

  const deleteSelected = async () => {
    if (!selected) return;
    if (!window.confirm(`删除素材 ${selected.sourceId}？`)) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await api.deleteKnowledgeItem(selected.sourceId);
      setMessage(`${selected.sourceId} 已删除并从检索中禁用`);
      await loadKnowledge();
    } catch (err) {
      setError(err instanceof Error ? err.message : "知识库删除失败");
    } finally {
      setBusy(false);
    }
  };

  if (!summary) return <div className="loading">{error || "正在加载知识库素材..."}</div>;

  return (
    <>
      <section className="hero-panel">
        <div>
          <h2>历史违规知识库</h2>
          <p>导入图片或视频后抽帧、过滤、向量化，启用素材参与 Milvus 相似检索。</p>
        </div>
        <div className="toolbar">
          <Button disabled={busy} icon={<ImagePlus size={16} />} onClick={() => imageInputRef.current?.click()}>
            上传图片
          </Button>
          <Button disabled={busy} icon={<UploadCloud size={16} />} onClick={() => videoInputRef.current?.click()}>
            上传视频
          </Button>
          <Button disabled={busy} onClick={() => bulkInputRef.current?.click()} variant="primary">
            批量导入
          </Button>
          <input ref={imageInputRef} type="file" accept="image/*" hidden onChange={(event) => void uploadFiles(event.target.files, "image")} />
          <input ref={videoInputRef} type="file" accept="video/mp4,video/quicktime,video/x-msvideo,video/x-matroska,video/webm" hidden onChange={(event) => void uploadFiles(event.target.files, "video")} />
          <input ref={bulkInputRef} type="file" accept="image/*,video/*" multiple hidden onChange={(event) => void uploadFiles(event.target.files)} />
        </div>
      </section>

      <Card>
        <div className="inline-form-grid">
          <label>
            入库标签
            <select value={uploadLabel} onChange={(event) => setUploadLabel(event.target.value as RiskLabel)}>
              {RISK_LABEL_OPTIONS.map((label) => (
                <option key={label} value={label}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label>
            外部素材 ID
            <input value={externalSourceId} onChange={(event) => setExternalSourceId(event.target.value)} placeholder="可选" />
          </label>
          <label className="checkbox-row">
            <input checked={enabled} onChange={(event) => setEnabled(event.target.checked)} type="checkbox" />
            入库完成后启用
          </label>
          <label className="wide">
            入库原因
            <input value={uploadReason} onChange={(event) => setUploadReason(event.target.value)} />
          </label>
        </div>
      </Card>

      <div className="metric-grid">
        <MetricCard label="可用素材" value={summary.enabled.toLocaleString()} note="enabled 参与检索" />
        <MetricCard label="处理中" value={summary.processing} note="processing 等待向量写入" />
        <MetricCard label="禁用案例" value={summary.disabled} note="disabled 不参与检索" />
        <MetricCard label="入库失败" value={summary.failed} note="可查看错误并重试" />
        <MetricCard label="模型版本" value="ViT-B-32" note={`openai · ${summary.collection}`} />
      </div>

      {(message || error) && <div className={`status-message ${error ? "error" : ""}`}>{error || message}</div>}

      <Card>
        <div className="filter-bar">
          <label>
            标签
            <select value={labelFilter} onChange={(event) => setLabelFilter(event.target.value as "all" | RiskLabel)}>
              <option value="all">全部</option>
              {RISK_LABEL_OPTIONS.map((label) => (
                <option key={label} value={label}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label>
            类型
            <select value={sourceTypeFilter} onChange={(event) => setSourceTypeFilter(event.target.value as "all" | "image" | "video")}>
              <option value="all">全部</option>
              <option value="image">image</option>
              <option value="video">video</option>
            </select>
          </label>
          <label>
            状态
            <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value as "all" | KnowledgeStatus)}>
              <option value="all">全部</option>
              <option value="enabled">enabled</option>
              <option value="processing">processing</option>
              <option value="disabled">disabled</option>
              <option value="failed">failed</option>
              <option value="deleted">deleted</option>
            </select>
          </label>
          <label>
            素材 ID
            <input value={sourceIdFilter} onChange={(event) => setSourceIdFilter(event.target.value)} placeholder="内部或外部 ID" />
          </label>
          <Button disabled={busy} icon={<Search size={16} />} onClick={() => void loadKnowledge()} variant="primary">
            查询
          </Button>
        </div>
      </Card>

      <div className="knowledge-layout">
        <Card noPadding>
          <div className="table-wrap">
            <table className="data-table knowledge-table">
              <thead>
                <tr>
                  <th>预览</th>
                  <th>素材 ID</th>
                  <th>类型</th>
                  <th>标签</th>
                  <th>帧数</th>
                  <th>模型</th>
                  <th>状态</th>
                  <th>启用</th>
                  <th>创建时间</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <tr className={item.sourceId === selected?.sourceId ? "selected" : ""} key={item.sourceId}>
                    <td>
                      {item.previewUrl ? <img alt={`${item.sourceId} 预览`} className="preview-thumb" src={item.previewUrl} /> : <div className="preview-thumb" />}
                    </td>
                    <td>{item.sourceId}</td>
                    <td>{item.sourceType}</td>
                    <td>{item.label}</td>
                    <td>{item.frameCount}</td>
                    <td>{item.modelVersion.split(":")[0]}</td>
                    <td>
                      <Badge tone={knowledgeStatusTone(item.status)}>{item.status}</Badge>
                    </td>
                    <td>
                      <Badge tone={item.enabled ? "pass" : "neutral"}>{item.enabled ? "是" : "否"}</Badge>
                    </td>
                    <td>{item.createdAt === "-" ? "-" : item.createdAt.slice(5)}</td>
                    <td>
                      <button type="button" className="link-button" onClick={() => setSelectedId(item.sourceId)}>
                        详情
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>

        {selected && (
          <Card title={`素材详情 · ${selected.sourceId}`}>
            {selected.previewUrl ? (
              <img alt={`${selected.sourceId} 关键帧预览`} className="large-media media-image" src={selected.previewUrl} />
            ) : (
              <MediaPlaceholder label="历史违规关键帧预览" className="large-media" />
            )}
            <p>{selected.reason}</p>
            <dl className="definition-list">
              <dt>来源说明</dt>
              <dd>{selected.source}</dd>
              <dt>外部业务 ID</dt>
              <dd>{selected.externalSourceId}</dd>
              <dt>向量状态</dt>
              <dd>Milvus 同步状态 · {selected.status}</dd>
              <dt>模型版本</dt>
              <dd>{selected.modelVersion}</dd>
            </dl>
            <div className="toolbar left">
              <Button disabled={busy || selected.status === "deleted"} onClick={() => void toggleSelected()} variant="danger">
                {selected.enabled ? "禁用案例" : "启用案例"}
              </Button>
              <Button disabled={busy || selected.status === "deleted"} icon={<Trash2 size={16} />} onClick={() => void deleteSelected()}>
                删除错误案例
              </Button>
            </div>
          </Card>
        )}
      </div>
    </>
  );
}
