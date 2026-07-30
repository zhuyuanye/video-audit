import type {
  AuditDetail,
  AuditTask,
  DashboardSummary,
  KnowledgeItem,
  KnowledgeSummary,
  RiskLabel,
  SystemConfig,
} from "../types";
import { DEFAULT_RISK_LABELS } from "../riskLabels";

const wait = (ms = 180) => new Promise((resolve) => window.setTimeout(resolve, ms));

const tasks: AuditTask[] = [
  {
    taskId: "audit_task_001",
    videoId: "video_001",
    externalVideoId: "biz_video_001",
    filename: "demo_overclaim.mp4",
    durationSeconds: 28,
    status: "reviewing",
    risk: true,
    label: "夸大宣传",
    confidence: 0.93,
    needHumanReview: false,
    createdAt: "2026-07-29 10:00",
    durationMs: 24000,
    currentStep: "qwen_review",
    forceQwenReview: false,
  },
  {
    taskId: "audit_task_002",
    videoId: "video_002",
    externalVideoId: null,
    filename: "normal_food.mov",
    durationSeconds: 12,
    status: "completed",
    risk: false,
    label: "-",
    confidence: 0.18,
    needHumanReview: false,
    createdAt: "2026-07-29 10:04",
    durationMs: 18000,
    currentStep: "completed",
    forceQwenReview: false,
  },
  {
    taskId: "audit_task_003",
    videoId: "video_003",
    externalVideoId: null,
    filename: "fake_science.mkv",
    durationSeconds: 44,
    status: "completed",
    risk: true,
    label: "无科学事实依据",
    confidence: 0.89,
    needHumanReview: false,
    createdAt: "2026-07-29 10:12",
    durationMs: 31000,
    currentStep: "completed",
    forceQwenReview: false,
  },
  {
    taskId: "audit_task_004",
    videoId: "video_004",
    externalVideoId: null,
    filename: "blur_short.webm",
    durationSeconds: 8,
    status: "manual_review",
    risk: null,
    label: "证据不足",
    confidence: 0.61,
    needHumanReview: true,
    createdAt: "2026-07-29 10:19",
    durationMs: 16000,
    currentStep: "manual_review",
    error: "图片过滤后有效关键帧不足；候选标签不一致。",
    forceQwenReview: false,
  },
  {
    taskId: "audit_task_005",
    videoId: "video_005",
    externalVideoId: null,
    filename: "bad_codec.avi",
    durationSeconds: null,
    status: "failed",
    risk: null,
    label: "-",
    confidence: null,
    needHumanReview: true,
    createdAt: "2026-07-29 10:24",
    durationMs: 3000,
    currentStep: "ffprobe",
    error: "ffprobe 解析失败：视频编码格式无法解析。",
    forceQwenReview: false,
  },
];

const knowledgeItems: KnowledgeItem[] = [
  {
    sourceId: "risk_1001",
    sourceType: "video",
    label: "夸大宣传",
    reason: "画面中出现绝对化功效承诺和无法证实的宣传话术。",
    source: "人工标注样本 / test-set-a",
    frameCount: 8,
    modelVersion: "ViT-B-32/openai",
    status: "enabled",
    enabled: true,
    externalSourceId: "external_risk_1001",
    previewUrl: null,
    createdAt: "2026-07-20",
  },
  {
    sourceId: "risk_1024",
    sourceType: "image",
    label: "性感低俗",
    reason: "图像包含低俗裸露暗示和擦边展示内容。",
    source: "历史审核导入",
    frameCount: 1,
    modelVersion: "ViT-B-32/openai",
    status: "enabled",
    enabled: true,
    externalSourceId: "external_risk_1024",
    previewUrl: null,
    createdAt: "2026-07-21",
  },
  {
    sourceId: "risk_1042",
    sourceType: "video",
    label: "无科学事实依据",
    reason: "画面传播缺少科学依据的恐吓性负面判断。",
    source: "运营批量导入",
    frameCount: 6,
    modelVersion: "ViT-B-32/openai",
    status: "processing",
    enabled: false,
    externalSourceId: "external_risk_1042",
    previewUrl: null,
    createdAt: "2026-07-28",
  },
  {
    sourceId: "risk_0880",
    sourceType: "video",
    label: "违背社会良好风尚",
    reason: "过期案例，价值导向标签规则待复核。",
    source: "旧知识库迁移",
    frameCount: 12,
    modelVersion: "ViT-B-32/openai",
    status: "disabled",
    enabled: false,
    externalSourceId: "external_risk_0880",
    previewUrl: null,
    createdAt: "2026-07-02",
  },
  {
    sourceId: "risk_1066",
    sourceType: "image",
    label: "暴恐",
    reason: "图片损坏，向量写入失败。",
    source: "运营批量导入",
    frameCount: 1,
    modelVersion: "ViT-B-32/openai",
    status: "failed",
    enabled: false,
    externalSourceId: "external_risk_1066",
    previewUrl: null,
    createdAt: "2026-07-29",
  },
];

export const mockApi = {
  async getAuditDashboard(): Promise<{ summary: DashboardSummary; tasks: AuditTask[] }> {
    await wait();
    return {
      summary: {
        totalToday: 128,
        processing: 12,
        completed: 96,
        risk: 18,
        manualReview: 7,
        qwenCalls: 34,
        qwenAverageLatencySeconds: 8.4,
      },
      tasks,
    };
  },

  async getAuditDetail(taskId = "audit_task_001"): Promise<AuditDetail> {
    await wait();
    const task = tasks.find((item) => item.taskId === taskId) ?? tasks[0];
    return {
      task,
      video: {
        videoUrl: null,
        externalVideoId: task.externalVideoId,
        callbackUrl: null,
        width: 1920,
        height: 1080,
        frameRate: "30fps",
        codec: "H.264",
        fileSizeMb: 36,
        hasAudio: true,
      },
      finalResult: {
        risk: true,
        label: "夸大宣传",
        confidence: 0.93,
        reason: "关键帧中出现绝对化功效承诺，缺少事实依据且容易误导用户。",
        decisionSource: "qwen_vl",
        hitFrameCount: 3,
        totalFrameCount: 8,
        maxSimilarity: 0.96,
        ruleScore: 0.91,
        needHumanReview: false,
      },
      qwenResult: {
        model: "qwen3-vl-plus",
        promptVersion: "risk-review-v1",
        latencyMs: 8400,
        confidence: 0.95,
        evidence: ["第1张图片出现绝对化承诺", "第2张图片出现无法证实的功效描述"],
      },
      audioResult: {
        status: "completed",
        provider: "qwen_asr",
        model: "qwen3-asr-flash",
        language: "zh",
        transcript: "这款产品百分百有效，使用后保证收益。",
        risk: true,
        label: "夸大宣传",
        reason: "音频转写命中风险关键词：百分百有效",
        confidence: 0.86,
        needHumanReview: false,
        evidenceSegments: [
          { start: null, end: null, text: "这款产品百分百有效，使用后保证收益。", label: "夸大宣传", keyword: "百分百有效" },
        ],
      },
      evidenceFrames: [
        { frameId: 4, frameIndex: 4, timestamp: 12.5, blurScore: 82, similarity: 0.96, hitLabel: "夸大宣传", similarCaseId: "risk_1001", imageUrl: null },
        { frameId: 6, frameIndex: 6, timestamp: 18.2, blurScore: 79, similarity: 0.92, hitLabel: "夸大宣传", similarCaseId: "risk_1001", imageUrl: null },
        { frameId: 7, frameIndex: 7, timestamp: 23.9, blurScore: 76, similarity: 0.89, hitLabel: "夸大宣传", similarCaseId: "risk_1001", imageUrl: null },
      ],
      similarCases: [
        { sourceId: "risk_1001", label: "夸大宣传", similarity: 0.96, reason: "绝对化功效承诺与无法证实表述", imageUrl: null },
        { sourceId: "risk_1042", label: "夸大宣传", similarity: 0.92, reason: "夸大收益与保证性话术", imageUrl: null },
        { sourceId: "risk_0977", label: "无科学事实依据", similarity: 0.31, reason: "低相似度干扰案例", imageUrl: null },
      ],
      aggregation: [
        { label: "夸大宣传", score: 0.91 },
        { label: "无科学事实依据", score: 0.32 },
        { label: "性感低俗", score: 0.18 },
      ],
      steps: [
        { name: "pending", label: "任务创建", state: "done", durationSeconds: 0 },
        { name: "probing", label: "元数据解析", state: "done", durationSeconds: 2 },
        { name: "extracting", label: "抽帧过滤", state: "done", durationSeconds: 7 },
        { name: "embedding", label: "CLIP 向量", state: "done", durationSeconds: 6 },
        { name: "searching", label: "Milvus 检索", state: "done", durationSeconds: 3 },
        { name: "aggregating", label: "帧级聚合", state: "done", durationSeconds: 1 },
        { name: "audio_review", label: "音频审核", state: "done", durationSeconds: 4 },
        { name: "reviewing", label: "Qwen-VL 复核", state: "current", durationSeconds: 8 },
        { name: "completed", label: "结果生成", state: "waiting" },
      ],
    };
  },

  async getKnowledge(): Promise<{ summary: KnowledgeSummary; items: KnowledgeItem[] }> {
    await wait();
    return {
      summary: {
        enabled: 12840,
        processing: 34,
        disabled: 182,
        failed: 9,
        deleted: 0,
        modelVersion: "ViT-B-32/openai",
        collection: "risk_frame_embeddings",
      },
      items: knowledgeItems,
    };
  },

  async getSystemConfig(): Promise<SystemConfig> {
    await wait();
    return {
      video: {
        minDurationSeconds: 1,
        maxDurationSeconds: 60,
        maxFileSizeMb: 200,
        maxResolution: "3840×2160",
        formats: ["MP4", "MOV", "AVI", "MKV", "WebM"],
      },
      frames: {
        min: 3,
        max: 12,
        blurThreshold: 60,
        phashDistance: 6,
        maxImageWidth: 1280,
      },
      vectorSearch: {
        collection: "risk_frame_embeddings",
        topK: 5,
        metric: "COSINE",
        similarityThreshold: 0.85,
        strongMatchThreshold: 0.95,
      },
      qwen: {
        enabled: true,
        model: "qwen3-vl-plus",
        promptVersion: "risk-review-v1",
        triggerMinScore: 0.75,
        triggerMaxScore: 0.95,
        timeoutSeconds: 60,
        maxRetries: 3,
        maxConcurrency: 5,
        maxImages: 3,
        forceQwenReview: true,
      },
      audio: {
        enabled: true,
        required: false,
        asrProvider: "qwen_asr",
        asrModel: "qwen3-asr-flash",
        timeoutSeconds: 60,
        maxRetries: 3,
        sampleRate: 16000,
        channels: 1,
      },
      labels: DEFAULT_RISK_LABELS,
      health: [
        { name: "API live", detail: "进程存活", state: "ok" },
        { name: "PostgreSQL", detail: "ready check", state: "ok" },
        { name: "Redis 队列", detail: "audit_queue / audio_queue / qwen_queue", state: "ok" },
        { name: "Milvus", detail: "risk_frame_embeddings", state: "ok" },
        { name: "Qwen-VL", detail: "外部 API 不在 ready 中调用", state: "warn" },
        { name: "音频审核", detail: "qwen_asr / audio_queue", state: "warn" },
      ],
      draftSavedAt: null,
    };
  },

  async submitManualReview(input: {
    videoId: string;
    decision: "risk" | "pass" | "continue";
    label: RiskLabel;
    reason: string;
    addToKnowledge: boolean;
    markSimilarCaseWrong: boolean;
  }): Promise<{ ok: true; message: string }> {
    await wait(360);
    return {
      ok: true,
      message: `${input.videoId} 已提交人工复核结果`,
    };
  },
};
