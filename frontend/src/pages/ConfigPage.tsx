import { FileCode2, Save } from "lucide-react";
import { useEffect, useState } from "react";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { ProgressBar } from "../components/ProgressBar";
import { api } from "../services/api";
import type { RiskLabel, SystemConfig } from "../types";

type ConfigSection = "frames" | "vectorSearch" | "qwen";

export function ConfigPage() {
  const [config, setConfig] = useState<SystemConfig | null>(null);
  const [yaml, setYaml] = useState("");
  const [newLabel, setNewLabel] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let mounted = true;
    setError(null);
    api
      .getSystemConfig()
      .then((data) => {
        if (mounted) setConfig(data);
      })
      .catch((err) => {
        if (mounted) setError(err instanceof Error ? err.message : "配置接口连接失败");
      });
    return () => {
      mounted = false;
    };
  }, []);

  const updateNumber = (section: ConfigSection, key: string, value: number) => {
    setConfig((current) => {
      if (!current) return current;
      return { ...current, [section]: { ...current[section], [key]: value } };
    });
  };

  const updateText = (section: ConfigSection, key: string, value: string) => {
    setConfig((current) => {
      if (!current) return current;
      return { ...current, [section]: { ...current[section], [key]: value } };
    });
  };

  const updateBoolean = (section: ConfigSection, key: string, value: boolean) => {
    setConfig((current) => {
      if (!current) return current;
      return { ...current, [section]: { ...current[section], [key]: value } };
    });
  };

  const addLabel = () => {
    const label = newLabel.trim() as RiskLabel;
    if (!label || !config || config.labels.includes(label)) return;
    setConfig({ ...config, labels: [...config.labels.filter((item) => item !== "正常"), label, "正常"] });
    setNewLabel("");
  };

  const removeLabel = (label: RiskLabel) => {
    if (!config || label === "正常") return;
    setConfig({ ...config, labels: config.labels.filter((item) => item !== label) });
  };

  const saveDraft = async () => {
    if (!config) return;
    setSaving(true);
    setError(null);
    setMessage(null);
    try {
      const result = await api.saveSystemConfigDraft(config);
      setMessage(result.message);
      const refreshed = await api.getSystemConfig();
      setConfig(refreshed);
      if (yaml) {
        setYaml(await api.getSystemConfigYaml());
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "配置草稿保存失败");
    } finally {
      setSaving(false);
    }
  };

  const viewYaml = async () => {
    setError(null);
    try {
      setYaml(await api.getSystemConfigYaml());
    } catch (err) {
      setError(err instanceof Error ? err.message : "配置 YAML 获取失败");
    }
  };

  if (error && !config) return <div className="loading">{error}</div>;
  if (!config) return <div className="loading">正在加载配置...</div>;

  return (
    <>
      <section className="hero-panel">
        <div>
          <h2>审核配置</h2>
          <p>运行参数来自环境变量；页面修改保存为管理后台草稿，生产应用前需由运维同步配置。</p>
        </div>
        <div className="toolbar">
          <Button icon={<FileCode2 size={16} />} onClick={() => void viewYaml()}>
            查看配置 YAML
          </Button>
          <Button disabled={saving} variant="primary" icon={<Save size={16} />} onClick={() => void saveDraft()}>
            {saving ? "保存中..." : "保存草稿"}
          </Button>
        </div>
      </section>

      {(message || error) && <div className={`status-message ${error ? "error" : ""}`}>{error || message}</div>}

      <div className="health-grid">
        {config.health.map((item) => (
          <div className="health-card" key={item.name}>
            <Badge tone={item.state === "ok" ? "pass" : item.state === "warn" ? "manual" : "failed"}>{item.name}</Badge>
            <span>{item.detail}</span>
          </div>
        ))}
      </div>

      <div className="config-layout">
        <div>
          <Card title="视频与抽帧限制">
            <ConfigRow label="视频时长" note="上传后由 Worker 校验" value={`${config.video.minDurationSeconds}～${config.video.maxDurationSeconds} 秒`} />
            <ConfigRow label="文件大小 / 分辨率" note={`支持 ${config.video.formats.join("/")}`} value={`≤${config.video.maxFileSizeMb}MB / ${config.video.maxResolution}`} />
            <EditableNumberRow label="最少关键帧" value={config.frames.min} min={1} onChange={(value) => updateNumber("frames", "min", value)} />
            <EditableNumberRow label="最多关键帧" value={config.frames.max} min={config.frames.min} onChange={(value) => updateNumber("frames", "max", value)} />
            <EditableNumberRow label="模糊阈值" value={config.frames.blurThreshold} min={0} step={1} onChange={(value) => updateNumber("frames", "blurThreshold", value)} />
            <EditableNumberRow label="pHash 去重距离" value={config.frames.phashDistance} min={0} step={1} onChange={(value) => updateNumber("frames", "phashDistance", value)} />
          </Card>

          <Card title="Milvus 检索与规则聚合">
            <ConfigRow label="Collection" note="绑定 CLIP 模型版本，禁止不同维度混写" value={config.vectorSearch.collection} mono />
            <EditableNumberRow label="TopK" value={config.vectorSearch.topK} min={1} step={1} onChange={(value) => updateNumber("vectorSearch", "topK", value)} />
            <ProgressBar label="相似度阈值" value={config.vectorSearch.similarityThreshold} />
            <EditableNumberRow label="相似度阈值" value={config.vectorSearch.similarityThreshold} min={0} max={1} step={0.01} onChange={(value) => updateNumber("vectorSearch", "similarityThreshold", value)} />
            <EditableNumberRow label="强匹配阈值" value={config.vectorSearch.strongMatchThreshold} min={0} max={1} step={0.01} onChange={(value) => updateNumber("vectorSearch", "strongMatchThreshold", value)} />
          </Card>
        </div>

        <div>
          <Card title="Qwen-VL 复核策略">
            <ConfigRow label="模型" note="DashScope / OpenAI 兼容 SDK" value={config.qwen.model} />
            <EditableTextRow label="Prompt 版本" value={config.qwen.promptVersion} onChange={(value) => updateText("qwen", "promptVersion", value)} />
            <EditableNumberRow label="触发下限" value={config.qwen.triggerMinScore} min={0} max={1} step={0.01} onChange={(value) => updateNumber("qwen", "triggerMinScore", value)} />
            <EditableNumberRow label="触发上限" value={config.qwen.triggerMaxScore} min={0} max={1} step={0.01} onChange={(value) => updateNumber("qwen", "triggerMaxScore", value)} />
            <EditableNumberRow label="超时秒数" value={config.qwen.timeoutSeconds} min={1} step={1} onChange={(value) => updateNumber("qwen", "timeoutSeconds", value)} />
            <EditableNumberRow label="最大重试" value={config.qwen.maxRetries} min={0} step={1} onChange={(value) => updateNumber("qwen", "maxRetries", value)} />
            <EditableNumberRow label="最大并发" value={config.qwen.maxConcurrency} min={1} step={1} onChange={(value) => updateNumber("qwen", "maxConcurrency", value)} />
            <EditableNumberRow label="最大图片数" value={config.qwen.maxImages} min={1} max={3} step={1} onChange={(value) => updateNumber("qwen", "maxImages", value)} />
            <EditableCheckboxRow label="force_qwen_review" value={config.qwen.forceQwenReview} onChange={(value) => updateBoolean("qwen", "forceQwenReview", value)} />
          </Card>

          <Card title="违规标签维护">
            <div className="label-chips">
              {config.labels.map((label) => (
                <button className="label-chip-button" disabled={label === "正常"} key={label} onClick={() => removeLabel(label as RiskLabel)} type="button">
                  <Badge tone={label === "正常" ? "pass" : "manual"}>{label}</Badge>
                </button>
              ))}
            </div>
            <div className="inline-form-grid label-add-row">
              <label>
                新标签
                <input value={newLabel} onChange={(event) => setNewLabel(event.target.value)} />
              </label>
              <Button onClick={addLabel}>新增标签</Button>
            </div>
            {config.draftSavedAt && <p>草稿保存时间：{config.draftSavedAt.replace("T", " ").slice(0, 19)}</p>}
          </Card>
        </div>
      </div>

      {yaml && (
        <Card title="配置 YAML">
          <pre className="yaml-panel">{yaml}</pre>
        </Card>
      )}
    </>
  );
}

function ConfigRow({ label, note, value, mono = false }: { label: string; note: string; value: string; mono?: boolean }) {
  return (
    <div className="config-row">
      <div>
        <strong>{label}</strong>
        <span>{note}</span>
      </div>
      <output className={mono ? "mono" : ""}>{value}</output>
    </div>
  );
}

function EditableNumberRow({
  label,
  value,
  min,
  max,
  step = 1,
  onChange,
}: {
  label: string;
  value: number;
  min?: number;
  max?: number;
  step?: number;
  onChange: (value: number) => void;
}) {
  return (
    <label className="config-row editable">
      <div>
        <strong>{label}</strong>
        <span>保存到配置草稿</span>
      </div>
      <input max={max} min={min} step={step} type="number" value={value} onChange={(event) => onChange(Number(event.target.value))} />
    </label>
  );
}

function EditableTextRow({ label, value, onChange }: { label: string; value: string; onChange: (value: string) => void }) {
  return (
    <label className="config-row editable">
      <div>
        <strong>{label}</strong>
        <span>保存到配置草稿</span>
      </div>
      <input value={value} onChange={(event) => onChange(event.target.value)} />
    </label>
  );
}

function EditableCheckboxRow({ label, value, onChange }: { label: string; value: boolean; onChange: (value: boolean) => void }) {
  return (
    <label className="config-row editable">
      <div>
        <strong>{label}</strong>
        <span>保存到配置草稿</span>
      </div>
      <input checked={value} type="checkbox" onChange={(event) => onChange(event.target.checked)} />
    </label>
  );
}
