export type ViewKey =
  | "audit-list"
  | "audit-detail"
  | "knowledge"
  | "config"
  | "manual-review";

export type TaskStatus =
  | "pending"
  | "probing"
  | "extracting"
  | "embedding"
  | "searching"
  | "aggregating"
  | "audio_reviewing"
  | "reviewing"
  | "completed"
  | "failed"
  | "manual_review";

export type DecisionSource =
  | "vector_rule"
  | "audio_rule"
  | "qwen_vl"
  | "manual_review"
  | "system_fallback"
  | (string & {});

export type RiskLabel =
  | "夸大宣传"
  | "违背社会良好风尚"
  | "无科学事实依据"
  | "性感低俗"
  | "暴恐"
  | "正常"
  | "证据不足"
  | (string & {});

export interface AuditTask {
  taskId: string;
  videoId: string;
  externalVideoId: string | null;
  filename: string;
  durationSeconds: number | null;
  status: TaskStatus;
  risk: boolean | null;
  label: RiskLabel | "-";
  confidence: number | null;
  needHumanReview: boolean;
  createdAt: string;
  durationMs: number | null;
  currentStep: string;
  error?: string | null;
  forceQwenReview: boolean;
  hasAudio: boolean | null;
  audioStatus: string | null;
  audioRisk: boolean | null;
  audioLabel: RiskLabel | null;
  audioNeedHumanReview: boolean;
}

export interface DashboardSummary {
  totalToday: number;
  processing: number;
  completed: number;
  risk: number;
  manualReview: number;
  qwenCalls: number;
  qwenAverageLatencySeconds: number;
}

export interface EvidenceFrame {
  frameId: number;
  frameIndex: number | null;
  timestamp: number;
  blurScore: number;
  similarity: number;
  hitLabel: RiskLabel;
  similarCaseId: string;
  imageUrl: string | null;
}

export interface SimilarCase {
  sourceId: string;
  label: RiskLabel;
  similarity: number;
  reason: string;
  imageUrl: string | null;
}

export interface AggregationLabel {
  label: RiskLabel;
  score: number;
}

export interface TaskStep {
  name: TaskStatus | "audio_review";
  label: string;
  state: "done" | "current" | "waiting" | "failed";
  durationSeconds?: number;
}

export interface AudioEvidenceSegment {
  start: number | null;
  end: number | null;
  text: string;
  label: RiskLabel | null;
  keyword: string | null;
}

export interface AudioResult {
  status: string;
  provider: string;
  model: string;
  language: string | null;
  transcript: string;
  risk: boolean | null;
  label: RiskLabel | null;
  reason: string;
  confidence: number | null;
  needHumanReview: boolean;
  evidenceSegments: AudioEvidenceSegment[];
}

export interface AuditDetail {
  task: AuditTask;
  video: {
    videoUrl: string | null;
    externalVideoId: string | null;
    callbackUrl: string | null;
    width: number;
    height: number;
    frameRate: string;
    codec: string;
    fileSizeMb: number;
    hasAudio: boolean;
  };
  finalResult: {
    risk: boolean;
    label: RiskLabel;
    confidence: number;
    reason: string;
    decisionSource: DecisionSource;
    hitFrameCount: number;
    totalFrameCount: number;
    maxSimilarity: number;
    ruleScore: number;
    needHumanReview: boolean;
  };
  qwenResult: {
    model: string;
    promptVersion: string;
    latencyMs: number;
    confidence: number;
    evidence: string[];
  };
  audioResult: AudioResult | null;
  evidenceFrames: EvidenceFrame[];
  similarCases: SimilarCase[];
  aggregation: AggregationLabel[];
  steps: TaskStep[];
}

export type KnowledgeStatus =
  | "processing"
  | "enabled"
  | "disabled"
  | "failed"
  | "deleted"
  | (string & {});

export interface KnowledgeItem {
  sourceId: string;
  sourceType: "image" | "video";
  label: RiskLabel;
  reason: string;
  source: string;
  frameCount: number;
  modelVersion: string;
  status: KnowledgeStatus;
  enabled: boolean;
  externalSourceId: string;
  previewUrl: string | null;
  createdAt: string;
}

export interface KnowledgeSummary {
  enabled: number;
  processing: number;
  disabled: number;
  failed: number;
  deleted: number;
  modelVersion: string;
  collection: string;
}

export interface SystemHealth {
  name: string;
  detail: string;
  state: "ok" | "warn" | "failed";
}

export interface SystemConfig {
  video: {
    minDurationSeconds: number;
    maxDurationSeconds: number;
    maxFileSizeMb: number;
    maxResolution: string;
    formats: string[];
  };
  frames: {
    min: number;
    max: number;
    blurThreshold: number;
    phashDistance: number;
    maxImageWidth: number;
  };
  vectorSearch: {
    collection: string;
    topK: number;
    metric: "COSINE";
    similarityThreshold: number;
    strongMatchThreshold: number;
  };
  qwen: {
    enabled: boolean;
    model: string;
    promptVersion: string;
    triggerMinScore: number;
    triggerMaxScore: number;
    timeoutSeconds: number;
    maxRetries: number;
    maxConcurrency: number;
    maxImages: number;
    forceQwenReview: boolean;
  };
  audio: {
    enabled: boolean;
    required: boolean;
    asrProvider: string;
    asrModel: string;
    timeoutSeconds: number;
    maxRetries: number;
    sampleRate: number;
    channels: number;
  };
  labels: RiskLabel[];
  health: SystemHealth[];
  draftSavedAt: string | null;
}
