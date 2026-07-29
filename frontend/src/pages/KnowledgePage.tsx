import { ImagePlus, UploadCloud } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Badge, knowledgeStatusTone } from "../components/Badge";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { MediaPlaceholder } from "../components/MediaPlaceholder";
import { MetricCard } from "../components/MetricCard";
import { mockApi } from "../services/mockApi";
import type { KnowledgeItem, KnowledgeStatus, KnowledgeSummary, RiskLabel } from "../types";

export function KnowledgePage() {
  const [summary, setSummary] = useState<KnowledgeSummary | null>(null);
  const [items, setItems] = useState<KnowledgeItem[]>([]);
  const [selectedId, setSelectedId] = useState("risk_1001");
  const [labelFilter, setLabelFilter] = useState<"all" | RiskLabel>("all");
  const [statusFilter, setStatusFilter] = useState<"all" | KnowledgeStatus>("all");

  useEffect(() => {
    let mounted = true;
    mockApi.getKnowledge().then((data) => {
      if (!mounted) return;
      setSummary(data.summary);
      setItems(data.items);
    });
    return () => {
      mounted = false;
    };
  }, []);

  const filteredItems = useMemo(() => {
    return items.filter((item) => {
      return (labelFilter === "all" || item.label === labelFilter) && (statusFilter === "all" || item.status === statusFilter);
    });
  }, [items, labelFilter, statusFilter]);

  const selected = items.find((item) => item.sourceId === selectedId) ?? items[0];

  if (!summary) return <div className="loading">正在加载知识库素材...</div>;

  return (
    <>
      <section className="hero-panel">
        <div>
          <h2>历史违规知识库</h2>
          <p>导入图片或视频后抽帧、过滤、向量化，启用素材参与 Milvus 相似检索。</p>
        </div>
        <div className="toolbar">
          <Button icon={<ImagePlus size={16} />}>上传图片</Button>
          <Button icon={<UploadCloud size={16} />}>上传视频</Button>
          <Button variant="primary">批量导入</Button>
        </div>
      </section>

      <div className="metric-grid">
        <MetricCard label="可用素材" value={summary.enabled.toLocaleString()} note="enabled 参与检索" />
        <MetricCard label="处理中" value={summary.processing} note="processing 等待向量写入" />
        <MetricCard label="禁用案例" value={summary.disabled} note="disabled 不参与检索" />
        <MetricCard label="入库失败" value={summary.failed} note="可查看错误并重试" />
        <MetricCard label="模型版本" value="ViT-B-32" note={`openai · ${summary.collection}`} />
      </div>

      <Card>
        <div className="filter-bar">
          <label>
            标签
            <select value={labelFilter} onChange={(event) => setLabelFilter(event.target.value as "all" | RiskLabel)}>
              <option value="all">全部</option>
              <option value="赌博">赌博</option>
              <option value="色情低俗">色情低俗</option>
              <option value="黑产广告">黑产广告</option>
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
            </select>
          </label>
          <Button variant="primary">按标签搜索</Button>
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
                {filteredItems.map((item) => (
                  <tr className={item.sourceId === selected?.sourceId ? "selected" : ""} key={item.sourceId}>
                    <td>
                      <div className="preview-thumb" />
                    </td>
                    <td>{item.sourceId}</td>
                    <td>{item.sourceType}</td>
                    <td>{item.label}</td>
                    <td>{item.frameCount}</td>
                    <td>ViT-B-32</td>
                    <td>
                      <Badge tone={knowledgeStatusTone(item.status)}>{item.status}</Badge>
                    </td>
                    <td>
                      <Badge tone={item.enabled ? "pass" : "neutral"}>{item.enabled ? "是" : "否"}</Badge>
                    </td>
                    <td>{item.createdAt.slice(5)}</td>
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
            <MediaPlaceholder label="历史违规关键帧预览" className="large-media" />
            <p>{selected.reason}</p>
            <dl className="definition-list">
              <dt>来源说明</dt>
              <dd>{selected.source}</dd>
              <dt>外部业务 ID</dt>
              <dd>{selected.externalSourceId}</dd>
              <dt>向量状态</dt>
              <dd>Milvus 已写入 · {selected.status}</dd>
              <dt>模型版本</dt>
              <dd>{selected.modelVersion}</dd>
            </dl>
            <div className="toolbar left">
              <Button variant="danger">{selected.enabled ? "禁用案例" : "启用案例"}</Button>
              <Button>删除错误案例</Button>
            </div>
          </Card>
        )}
      </div>
    </>
  );
}
