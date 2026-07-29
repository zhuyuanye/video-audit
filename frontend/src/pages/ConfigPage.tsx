import { FileCode2, Save } from "lucide-react";
import { useEffect, useState } from "react";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { ProgressBar } from "../components/ProgressBar";
import { mockApi } from "../services/mockApi";
import type { SystemConfig } from "../types";

export function ConfigPage() {
  const [config, setConfig] = useState<SystemConfig | null>(null);

  useEffect(() => {
    let mounted = true;
    mockApi.getSystemConfig().then((data) => {
      if (mounted) setConfig(data);
    });
    return () => {
      mounted = false;
    };
  }, []);

  if (!config) return <div className="loading">正在加载配置...</div>;

  return (
    <>
      <section className="hero-panel">
        <div>
          <h2>审核配置</h2>
          <p>MVP 可先使用配置文件；此页面作为后续管理入口，范围只覆盖 PRD 中已定义参数。</p>
        </div>
        <div className="toolbar">
          <Button icon={<FileCode2 size={16} />}>查看配置 YAML</Button>
          <Button variant="primary" icon={<Save size={16} />}>
            保存草稿
          </Button>
        </div>
      </section>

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
            <ConfigRow label="视频时长" note="上传后校验，不等待审核完成" value={`${config.video.minDurationSeconds}～${config.video.maxDurationSeconds} 秒`} />
            <ConfigRow label="文件大小 / 分辨率" note={`支持 ${config.video.formats.join("/")}`} value={`≤${config.video.maxFileSizeMb}MB / 4K`} />
            <ConfigRow label="关键帧数量" note="按视频时长区间配置" value={`${config.frames.min}～${config.frames.max} 张`} />
            <ConfigRow label="模糊阈值 / pHash" note="黑帧、模糊帧、重复帧过滤" value={`${config.frames.blurThreshold} / ≤${config.frames.phashDistance}`} />
          </Card>

          <Card title="Milvus 检索与规则聚合">
            <ConfigRow label="Collection" note="绑定 CLIP 模型版本，禁止不同维度混写" value={config.vectorSearch.collection} mono />
            <ConfigRow label="TopK / Metric" note="每帧返回历史相似案例" value={`${config.vectorSearch.topK} / ${config.vectorSearch.metric}`} />
            <ProgressBar label="相似度阈值" value={config.vectorSearch.similarityThreshold} />
            <ProgressBar label="强匹配阈值" value={config.vectorSearch.strongMatchThreshold} />
          </Card>
        </div>

        <div>
          <Card title="Qwen-VL 复核策略">
            <ConfigRow label="模型" note="DashScope / OpenAI 兼容 SDK" value={config.qwen.model} />
            <ConfigRow label="触发区间" note="低于 0.75 规则通过，高于 0.95 可规则直判" value={`${config.qwen.triggerMinScore}～${config.qwen.triggerMaxScore}`} />
            <ConfigRow label="超时 / 重试" note="指数退避；连续失败进入人工复核" value={`${config.qwen.timeoutSeconds}s / ${config.qwen.maxRetries} 次`} />
            <ConfigRow label="并发 / 图片数" note="只传证据帧，不传全量视频" value={`${config.qwen.maxConcurrency} / 最多 ${config.qwen.maxImages} 张`} />
            <ProgressBar label="测试期开关 force_qwen_review" value={config.qwen.forceQwenReview ? 0.72 : 0.08} tone="processing" />
          </Card>

          <Card title="违规标签维护">
            <div className="label-chips">
              {config.labels
                .filter((label) => label !== "正常")
                .map((label) => (
                  <Badge key={label} tone="pass">
                    {label}
                  </Badge>
                ))}
            </div>
            <p>第一阶段建议先支持 3 类标签；Qwen-VL 输出 label 必须在允许标签字典内。</p>
            <Button>新增标签</Button>
          </Card>
        </div>
      </div>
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
