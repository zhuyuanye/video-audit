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
  | "reviewing"
  | "completed"
  | "failed"
  | "manual_review";

export type DecisionSource =
  | "vector_rule"
  | "qwen_vl"
  | "manual_review"
  | "system_fallback";

export type RiskLabel = "赌博" | "色情低俗" | "黑产广告" | "正常" | "证据不足";

export interface AuditTask {
  taskId: string;
  videoId: string;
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
  timestamp: number;
  blurScore: number;
  similarity: number;
  hitLabel: RiskLabel;
  similarCaseId: string;
}

export interface SimilarCase {
  sourceId: string;
  label: RiskLabel;
  similarity: number;
  reason: string;
}

export interface AggregationLabel {
  label: RiskLabel;
  score: number;
}

export interface TaskStep {
  name: TaskStatus;
  label: string;
  state: "done" | "current" | "waiting" | "failed";
  durationSeconds?: number;
}

export interface AuditDetail {
  task: AuditTask;
  video: {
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
  | "deleted";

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
  createdAt: string;
}

export interface KnowledgeSummary {
  enabled: number;
  processing: number;
  disabled: number;
  failed: number;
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
    triggerMinScore: number;
    triggerMaxScore: number;
    timeoutSeconds: number;
    maxRetries: number;
    maxConcurrency: number;
    maxImages: number;
    forceQwenReview: boolean;
  };
  labels: RiskLabel[];
  health: SystemHealth[];
}
