import type {
  AuditDetail,
  AuditTask,
  DashboardSummary,
  DecisionSource,
  KnowledgeItem,
  KnowledgeStatus,
  KnowledgeSummary,
  RiskLabel,
  SystemConfig,
  SystemHealth,
  TaskStatus,
} from "../types";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "";
const knownTaskStatuses: TaskStatus[] = [
  "pending",
  "probing",
  "extracting",
  "embedding",
  "searching",
  "aggregating",
  "audio_reviewing",
  "reviewing",
  "completed",
  "failed",
  "manual_review",
];

class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

function apiUrl(path: string | null | undefined): string | null {
  if (!path) return null;
  if (/^https?:\/\//i.test(path)) return path;
  return `${API_BASE}${path}`;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!response.ok) {
    const detail = await response.text();
    throw new ApiError(detail || response.statusText, response.status);
  }
  return (await response.json()) as T;
}

async function requestText(path: string, init: RequestInit = {}): Promise<string> {
  const response = await fetch(`${API_BASE}${path}`, init);
  if (!response.ok) {
    const detail = await response.text();
    throw new ApiError(detail || response.statusText, response.status);
  }
  return response.text();
}

function queryString(values: Record<string, string | number | boolean | null | undefined>): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(values)) {
    if (value !== null && value !== undefined && value !== "") params.set(key, String(value));
  }
  const query = params.toString();
  return query ? `?${query}` : "";
}

function asTaskStatus(value: string | null | undefined): TaskStatus {
  return knownTaskStatuses.includes(value as TaskStatus) ? (value as TaskStatus) : "pending";
}

function asRiskLabel(value: string | null | undefined, fallback: RiskLabel | "-" = "-"): RiskLabel | "-" {
  return value ? (value as RiskLabel) : fallback;
}

function formatDate(value: string | null | undefined): string {
  if (!value) return "-";
  return value.replace("T", " ").slice(0, 16);
}

function mapTask(raw: RawTask): AuditTask {
  return {
    taskId: raw.task_id,
    videoId: raw.video_id,
    externalVideoId: raw.external_video_id ?? null,
    filename: raw.filename || "-",
    durationSeconds: raw.duration_seconds ?? null,
    status: asTaskStatus(raw.status),
    risk: raw.risk ?? null,
    label: asRiskLabel(raw.label),
    confidence: raw.confidence ?? null,
    needHumanReview: raw.need_human_review ?? false,
    createdAt: formatDate(raw.created_at),
    durationMs: raw.duration_ms ?? null,
    currentStep: raw.current_step || raw.status,
    error: raw.error ?? null,
    forceQwenReview: raw.force_qwen_review ?? false,
    hasAudio: raw.has_audio ?? null,
    audioStatus: raw.audio_status ?? null,
    audioRisk: raw.audio_risk ?? null,
    audioLabel: raw.audio_label ? (raw.audio_label as RiskLabel) : null,
    audioNeedHumanReview: raw.audio_need_human_review ?? false,
    adStatus: raw.ad_status ?? null,
    adRisk: raw.ad_risk ?? null,
    adLabel: raw.ad_label ? (raw.ad_label as RiskLabel) : null,
    adRiskLevel: raw.ad_risk_level ?? null,
    adNeedHumanReview: raw.ad_need_human_review ?? false,
  };
}

function mapSummary(raw: RawDashboardSummary): DashboardSummary {
  return {
    totalToday: raw.total_today,
    processing: raw.processing,
    completed: raw.completed,
    risk: raw.risk,
    manualReview: raw.manual_review,
    qwenCalls: raw.qwen_calls,
    qwenAverageLatencySeconds: raw.qwen_average_latency_seconds,
  };
}

function mapDetail(raw: RawAuditDetail): AuditDetail {
  const task = mapTask(raw.task);
  const final = raw.final_result;
  const fallbackLabel = asRiskLabel(final?.candidate_label || final?.label || task.label || "正常", "正常") as RiskLabel;
  const evidenceFrames = raw.evidence_frames.map((item, index) => ({
    frameId: Number(item.frame_id) || item.frame_index || index + 1,
    frameIndex: item.frame_index,
    timestamp: item.timestamp ?? 0,
    blurScore: item.blur_score ?? 0,
    similarity: item.similarity ?? 0,
    hitLabel: asRiskLabel(item.hit_label || final?.candidate_label || final?.label, fallbackLabel) as RiskLabel,
    similarCaseId: item.similar_case_id || "-",
    imageUrl: apiUrl(item.evidence_url),
  }));
  const similarCases = raw.similar_cases.map((item) => ({
    sourceId: item.source_id || "-",
    label: asRiskLabel(item.label, fallbackLabel) as RiskLabel,
    similarity: item.similarity ?? 0,
    reason: item.reason || "-",
    imageUrl: apiUrl(item.image_url),
  }));
  const aggregation = raw.aggregation.length
    ? raw.aggregation.map((item) => ({ label: asRiskLabel(item.label, fallbackLabel) as RiskLabel, score: item.score }))
    : [{ label: fallbackLabel, score: final?.rule_score ?? final?.confidence ?? task.confidence ?? 0 }];

  return {
    task,
    video: {
      videoUrl: apiUrl(raw.video.video_url),
      externalVideoId: raw.video.external_video_id ?? null,
      callbackUrl: raw.video.callback_url ?? null,
      width: raw.video.width ?? 0,
      height: raw.video.height ?? 0,
      frameRate: raw.video.frame_rate ? `${raw.video.frame_rate}fps` : "-",
      codec: raw.video.codec || "-",
      fileSizeMb: raw.video.file_size_mb ?? 0,
      hasAudio: raw.video.has_audio ?? false,
      advertiserId: raw.video.advertiser_id ?? null,
      productName: raw.video.product_name ?? null,
      industryCategory: raw.video.industry_category ?? null,
      landingPageUrl: raw.video.landing_page_url ?? null,
      targetAudience: raw.video.target_audience ?? null,
      adTitle: raw.video.ad_title ?? null,
      qualificationStatus: raw.video.qualification_status ?? null,
      preReviewStatus: raw.video.pre_review_status ?? null,
    },
    finalResult: {
      risk: final?.risk ?? task.risk ?? false,
      label: fallbackLabel,
      confidence: final?.confidence ?? task.confidence ?? 0,
      reason: final?.reason || task.error || "审核结果尚未生成。",
      decisionSource: (final?.decision_source || "system_fallback") as DecisionSource,
      hitFrameCount: final?.hit_frame_count ?? evidenceFrames.length,
      totalFrameCount: final?.total_frame_count ?? evidenceFrames.length,
      maxSimilarity: final?.max_similarity ?? Math.max(0, ...evidenceFrames.map((item) => item.similarity)),
      ruleScore: final?.rule_score ?? final?.confidence ?? task.confidence ?? 0,
      needHumanReview: final?.need_human_review ?? task.needHumanReview,
    },
    qwenResult: {
      model: raw.qwen_result?.model || "qwen3-vl-plus",
      promptVersion: raw.qwen_result?.prompt_version || "risk-review-v1",
      latencyMs: raw.qwen_result?.latency_ms ?? 0,
      confidence: final?.confidence ?? task.confidence ?? 0,
      evidence: raw.qwen_result?.status ? [`Qwen 调用状态：${raw.qwen_result.status}`] : ["尚无 Qwen 调用日志"],
    },
    audioResult: raw.audio_result
      ? {
          status: raw.audio_result.status || "-",
          provider: raw.audio_result.provider || "-",
          model: raw.audio_result.model || "-",
          language: raw.audio_result.language ?? null,
          transcript: raw.audio_result.transcript || "",
          risk: raw.audio_result.risk ?? null,
          label: raw.audio_result.label ? (raw.audio_result.label as RiskLabel) : null,
          reason: raw.audio_result.reason || "-",
          confidence: raw.audio_result.confidence ?? null,
          needHumanReview: raw.audio_result.need_human_review ?? false,
          evidenceSegments: (raw.audio_result.evidence_segments || []).map((segment) => ({
            start: segment.start ?? null,
            end: segment.end ?? null,
            text: segment.text || "",
            label: segment.label ? (segment.label as RiskLabel) : null,
            keyword: segment.keyword || null,
          })),
        }
      : null,
    adResult: raw.ad_result
      ? {
          status: raw.ad_result.status || "-",
          risk: raw.ad_result.risk ?? null,
          riskLevel: raw.ad_result.risk_level ?? null,
          label: raw.ad_result.label ? (raw.ad_result.label as RiskLabel) : null,
          reason: raw.ad_result.reason || "-",
          confidence: raw.ad_result.confidence ?? null,
          needHumanReview: raw.ad_result.need_human_review ?? false,
          missingMaterials: raw.ad_result.missing_materials || [],
          rejectReasons: raw.ad_result.reject_reasons || [],
          issues: (raw.ad_result.issues || []).map((issue) => ({
            code: issue.code || null,
            label: issue.label ? (issue.label as RiskLabel) : null,
            level: issue.level || null,
            reason: issue.reason || null,
            confidence: issue.confidence ?? null,
            evidence: issue.evidence || null,
          })),
        }
      : null,
    evidenceFrames,
    similarCases,
    aggregation,
    steps: raw.steps.map((step) => ({
      name: step.name === "audio_review" || step.name === "ad_review" ? step.name : asTaskStatus(step.name),
      label: step.label,
      state: step.state,
      durationSeconds: step.duration_seconds ?? undefined,
    })),
  };
}

function mapKnowledge(raw: RawKnowledgeItem): KnowledgeItem {
  return {
    sourceId: raw.source_id,
    sourceType: raw.source_type === "video" ? "video" : "image",
    label: asRiskLabel(raw.label || "证据不足", "证据不足") as RiskLabel,
    reason: raw.reason || "-",
    source: "后端知识库",
    frameCount: raw.frame_count ?? 0,
    modelVersion: raw.model_version || "ViT-B-32/openai",
    status: (raw.status || "processing") as KnowledgeStatus,
    enabled: raw.enabled ?? raw.status === "enabled",
    externalSourceId: raw.external_source_id || raw.source_id,
    previewUrl: apiUrl(raw.preview_url),
    createdAt: formatDate(raw.created_at),
  };
}

function mapKnowledgeSummary(raw: RawKnowledgeSummary | null | undefined, items: KnowledgeItem[]): KnowledgeSummary {
  if (raw) {
    return {
      enabled: raw.enabled,
      processing: raw.processing,
      disabled: raw.disabled,
      failed: raw.failed,
      deleted: raw.deleted ?? 0,
      modelVersion: raw.model_version,
      collection: raw.collection,
    };
  }
  return {
    enabled: items.filter((item) => item.status === "enabled").length,
    processing: items.filter((item) => item.status === "processing").length,
    disabled: items.filter((item) => item.status === "disabled").length,
    failed: items.filter((item) => item.status === "failed").length,
    deleted: items.filter((item) => item.status === "deleted").length,
    modelVersion: items[0]?.modelVersion || "ViT-B-32/openai",
    collection: "risk_frame_embeddings",
  };
}

function mapConfig(raw: RawSystemConfig, health: SystemHealth[] = raw.health): SystemConfig {
  return {
    video: {
      minDurationSeconds: raw.video.min_duration_seconds,
      maxDurationSeconds: raw.video.max_duration_seconds,
      maxFileSizeMb: raw.video.max_file_size_mb,
      maxResolution: raw.video.max_resolution,
      formats: raw.video.formats,
    },
    frames: {
      min: raw.frames.min,
      max: raw.frames.max,
      blurThreshold: raw.frames.blur_threshold,
      phashDistance: raw.frames.phash_distance,
      maxImageWidth: raw.frames.max_image_width,
    },
    vectorSearch: {
      collection: raw.vector_search.collection,
      topK: raw.vector_search.top_k,
      metric: "COSINE",
      similarityThreshold: raw.vector_search.similarity_threshold,
      strongMatchThreshold: raw.vector_search.strong_match_threshold,
    },
    qwen: {
      enabled: raw.qwen.enabled,
      model: raw.qwen.model,
      promptVersion: raw.qwen.prompt_version,
      triggerMinScore: raw.qwen.trigger_min_score,
      triggerMaxScore: raw.qwen.trigger_max_score,
      timeoutSeconds: raw.qwen.timeout_seconds,
      maxRetries: raw.qwen.max_retries,
      maxConcurrency: raw.qwen.max_concurrency,
      maxImages: raw.qwen.max_images,
      forceQwenReview: raw.qwen.force_qwen_review,
    },
    audio: {
      enabled: raw.audio.enabled,
      required: raw.audio.required,
      asrProvider: raw.audio.asr_provider,
      asrModel: raw.audio.asr_model,
      timeoutSeconds: raw.audio.timeout_seconds,
      maxRetries: raw.audio.max_retries,
      sampleRate: raw.audio.sample_rate,
      channels: raw.audio.channels,
    },
    ad: {
      enabled: raw.ad.enabled,
      required: raw.ad.required,
      sensitiveIndustries: raw.ad.sensitive_industries,
      preReviewIndustries: raw.ad.pre_review_industries,
      prohibitedIndustries: raw.ad.prohibited_industries,
      absoluteTerms: raw.ad.absolute_terms,
      claimPromiseTerms: raw.ad.claim_promise_terms,
      priceMisleadingTerms: raw.ad.price_misleading_terms,
    },
    labels: raw.labels as RiskLabel[],
    health,
    draftSavedAt: raw.draft_saved_at ?? null,
  };
}

async function readHealth(base: RawSystemConfig): Promise<SystemHealth[]> {
  try {
    return await request<SystemHealth[]>("/api/v1/system/health");
  } catch {
    return base.health;
  }
}

function toRawConfig(config: SystemConfig): RawSystemConfig {
  return {
    video: {
      min_duration_seconds: config.video.minDurationSeconds,
      max_duration_seconds: config.video.maxDurationSeconds,
      max_file_size_mb: config.video.maxFileSizeMb,
      max_resolution: config.video.maxResolution,
      formats: config.video.formats,
    },
    frames: {
      min: config.frames.min,
      max: config.frames.max,
      blur_threshold: config.frames.blurThreshold,
      phash_distance: config.frames.phashDistance,
      max_image_width: config.frames.maxImageWidth,
    },
    vector_search: {
      collection: config.vectorSearch.collection,
      top_k: config.vectorSearch.topK,
      metric: config.vectorSearch.metric,
      similarity_threshold: config.vectorSearch.similarityThreshold,
      strong_match_threshold: config.vectorSearch.strongMatchThreshold,
    },
    qwen: {
      enabled: config.qwen.enabled,
      model: config.qwen.model,
      prompt_version: config.qwen.promptVersion,
      trigger_min_score: config.qwen.triggerMinScore,
      trigger_max_score: config.qwen.triggerMaxScore,
      timeout_seconds: config.qwen.timeoutSeconds,
      max_retries: config.qwen.maxRetries,
      max_concurrency: config.qwen.maxConcurrency,
      max_images: config.qwen.maxImages,
      force_qwen_review: config.qwen.forceQwenReview,
    },
    audio: {
      enabled: config.audio.enabled,
      required: config.audio.required,
      asr_provider: config.audio.asrProvider,
      asr_model: config.audio.asrModel,
      timeout_seconds: config.audio.timeoutSeconds,
      max_retries: config.audio.maxRetries,
      sample_rate: config.audio.sampleRate,
      channels: config.audio.channels,
    },
    ad: {
      enabled: config.ad.enabled,
      required: config.ad.required,
      sensitive_industries: config.ad.sensitiveIndustries,
      pre_review_industries: config.ad.preReviewIndustries,
      prohibited_industries: config.ad.prohibitedIndustries,
      absolute_terms: config.ad.absoluteTerms,
      claim_promise_terms: config.ad.claimPromiseTerms,
      price_misleading_terms: config.ad.priceMisleadingTerms,
    },
    labels: config.labels,
    health: config.health,
    draft_saved_at: config.draftSavedAt,
  };
}

export const api = {
  async getAuditDashboard(filters: AuditDashboardFilters = {}): Promise<{ summary: DashboardSummary; tasks: AuditTask[] }> {
    const data = await request<RawAuditTaskPage>(
      `/api/v1/audit/tasks${queryString({
        page_size: 100,
        status: filters.status === "all" ? null : filters.status,
        risk: filters.risk,
        manual_review: filters.manualReview,
        label: filters.label === "all" ? null : filters.label,
        created_from: filters.createdFrom,
        created_to: filters.createdTo,
      })}`,
    );
    return { summary: mapSummary(data.summary), tasks: data.items.map(mapTask) };
  },

  async uploadAuditVideo(input: AuditUploadInput): Promise<{ taskId: string; videoId: string; status: string }> {
    const form = new FormData();
    form.append("file", input.file);
    if (input.externalVideoId) form.append("external_video_id", input.externalVideoId);
    if (input.callbackUrl) form.append("callback_url", input.callbackUrl);
    form.append("force_qwen_review", String(input.forceQwenReview ?? false));
    if (input.advertiserId) form.append("advertiser_id", input.advertiserId);
    if (input.productName) form.append("product_name", input.productName);
    if (input.industryCategory) form.append("industry_category", input.industryCategory);
    if (input.landingPageUrl) form.append("landing_page_url", input.landingPageUrl);
    if (input.targetAudience) form.append("target_audience", input.targetAudience);
    if (input.adTitle) form.append("ad_title", input.adTitle);
    if (input.qualificationStatus) form.append("qualification_status", input.qualificationStatus);
    if (input.preReviewStatus) form.append("pre_review_status", input.preReviewStatus);
    const data = await request<RawAccepted>("/api/v1/audit/videos", { method: "POST", body: form });
    return { taskId: data.task_id, videoId: data.video_id, status: data.status };
  },

  async getAuditDetail(taskId: string): Promise<AuditDetail> {
    const data = await request<RawAuditDetail>(`/api/v1/audit/tasks/${taskId}/detail`);
    return mapDetail(data);
  },

  async retryTask(taskId: string): Promise<void> {
    await request(`/api/v1/audit/tasks/${taskId}/retry`, { method: "POST" });
  },

  async retryTaskStep(taskId: string, step: string): Promise<void> {
    await request(`/api/v1/audit/tasks/${taskId}/steps/${step}/retry`, { method: "POST" });
  },

  async requestManualReview(videoId: string): Promise<{ ok: boolean; message: string }> {
    return request(`/api/v1/manual-reviews/${videoId}/request`, { method: "POST" });
  },

  async getKnowledge(filters: KnowledgeFilters = {}): Promise<{ summary: KnowledgeSummary; items: KnowledgeItem[] }> {
    const data = await request<RawKnowledgePage>(
      `/api/v1/knowledge/items${queryString({
        page_size: 100,
        label: filters.label === "all" ? null : filters.label,
        status: filters.status === "all" ? null : filters.status,
        source_type: filters.sourceType === "all" ? null : filters.sourceType,
        source_id: filters.sourceId,
      })}`,
    );
    const items = data.items.map(mapKnowledge);
    return { summary: mapKnowledgeSummary(data.summary, items), items };
  },

  async uploadKnowledge(input: KnowledgeUploadInput): Promise<{ sourceId: string; status: string }> {
    const form = new FormData();
    form.append("file", input.file);
    form.append("label", input.label);
    form.append("reason", input.reason);
    if (input.externalSourceId) form.append("external_source_id", input.externalSourceId);
    form.append("enabled", String(input.enabled));
    const endpoint = input.sourceType === "video" ? "/api/v1/knowledge/videos" : "/api/v1/knowledge/images";
    const data = await request<RawKnowledgeAccepted>(endpoint, { method: "POST", body: form });
    return { sourceId: data.source_id, status: data.status };
  },

  async updateKnowledgeItem(sourceId: string, enabled: boolean): Promise<void> {
    await request(`/api/v1/knowledge/items/${sourceId}`, {
      method: "PATCH",
      body: JSON.stringify({ enabled }),
    });
  },

  async deleteKnowledgeItem(sourceId: string): Promise<void> {
    await request(`/api/v1/knowledge/items/${sourceId}`, { method: "DELETE" });
  },

  async getSystemConfig(): Promise<SystemConfig> {
    const data = await request<RawSystemConfig>("/api/v1/system/config");
    return mapConfig(data, await readHealth(data));
  },

  async saveSystemConfigDraft(config: SystemConfig): Promise<{ ok: boolean; message: string }> {
    return request("/api/v1/system/config/draft", {
      method: "PUT",
      body: JSON.stringify(toRawConfig(config)),
    });
  },

  async getSystemConfigYaml(): Promise<string> {
    return requestText("/api/v1/system/config/yaml");
  },

  async getManualReviewTask(): Promise<AuditDetail | null> {
    const data = await request<RawManualReviewPage>("/api/v1/manual-reviews/pending?limit=1");
    return data.items[0] ? mapDetail(data.items[0]) : null;
  },

  async submitManualReview(input: {
    videoId: string;
    decision: "risk" | "pass" | "continue";
    label: RiskLabel;
    reason: string;
    addToKnowledge: boolean;
    markSimilarCaseWrong: boolean;
  }): Promise<{ ok: boolean; message: string }> {
    return request(`/api/v1/manual-reviews/${input.videoId}`, {
      method: "POST",
      body: JSON.stringify({
        decision: input.decision,
        label: input.label,
        reason: input.reason,
        add_to_knowledge: input.addToKnowledge,
        mark_similar_case_wrong: input.markSimilarCaseWrong,
      }),
    });
  },
};

interface RawAccepted {
  task_id: string;
  video_id: string;
  status: string;
}

interface AuditDashboardFilters {
  status?: "all" | TaskStatus;
  risk?: boolean | null;
  manualReview?: boolean | null;
  label?: "all" | RiskLabel;
  createdFrom?: string;
  createdTo?: string;
}

interface AuditUploadInput {
  file: File;
  externalVideoId?: string;
  callbackUrl?: string;
  forceQwenReview?: boolean;
  advertiserId?: string;
  productName?: string;
  industryCategory?: string;
  landingPageUrl?: string;
  targetAudience?: string;
  adTitle?: string;
  qualificationStatus?: string;
  preReviewStatus?: string;
}

interface KnowledgeFilters {
  label?: "all" | RiskLabel;
  status?: "all" | KnowledgeStatus;
  sourceType?: "all" | "image" | "video";
  sourceId?: string;
}

interface KnowledgeUploadInput {
  file: File;
  sourceType: "image" | "video";
  label: RiskLabel;
  reason: string;
  externalSourceId?: string;
  enabled: boolean;
}

interface RawKnowledgeAccepted {
  source_id: string;
  status: string;
}

interface RawTask {
  task_id: string;
  video_id: string;
  external_video_id: string | null;
  filename: string | null;
  duration_seconds: number | null;
  status: string;
  progress: number;
  risk: boolean | null;
  label: string | null;
  confidence: number | null;
  need_human_review: boolean;
  created_at: string | null;
  updated_at: string | null;
  duration_ms: number | null;
  current_step: string | null;
  error: string | null;
  force_qwen_review: boolean;
  has_audio: boolean | null;
  audio_status: string | null;
  audio_risk: boolean | null;
  audio_label: string | null;
  audio_need_human_review: boolean;
  ad_status: string | null;
  ad_risk: boolean | null;
  ad_label: string | null;
  ad_risk_level: string | null;
  ad_need_human_review: boolean;
}

interface RawDashboardSummary {
  total_today: number;
  processing: number;
  completed: number;
  risk: number;
  manual_review: number;
  qwen_calls: number;
  qwen_average_latency_seconds: number;
}

interface RawAuditTaskPage {
  items: RawTask[];
  summary: RawDashboardSummary;
}

interface RawAuditDetail {
  task: RawTask;
  video: {
    video_url: string | null;
    external_video_id: string | null;
    callback_url: string | null;
    width: number | null;
    height: number | null;
    frame_rate: number | null;
    codec: string | null;
    file_size_mb: number | null;
    has_audio: boolean | null;
    advertiser_id: string | null;
    product_name: string | null;
    industry_category: string | null;
    landing_page_url: string | null;
    target_audience: string | null;
    ad_title: string | null;
    qualification_status: string | null;
    pre_review_status: string | null;
  };
  final_result: {
    risk: boolean | null;
    label: string | null;
    confidence: number | null;
    reason: string | null;
    decision_source: string | null;
    need_human_review: boolean;
    hit_frame_count: number | null;
    total_frame_count: number | null;
    max_similarity: number | null;
    rule_score: number | null;
    candidate_label: string | null;
  } | null;
  qwen_result: {
    model: string | null;
    prompt_version: string | null;
    latency_ms: number | null;
    status: string | null;
    retry_count: number | null;
  } | null;
  audio_result: {
    status: string | null;
    provider: string | null;
    model: string | null;
    prompt_version: string | null;
    language: string | null;
    transcript: string | null;
    risk: boolean | null;
    label: string | null;
    reason: string | null;
    confidence: number | null;
    need_human_review: boolean;
    evidence_segments: Array<{
      start: number | null;
      end: number | null;
      text: string | null;
      label: string | null;
      keyword: string | null;
    }>;
  } | null;
  ad_result: {
    status: string | null;
    risk: boolean | null;
    risk_level: string | null;
    label: string | null;
    reason: string | null;
    confidence: number | null;
    need_human_review: boolean;
    missing_materials: string[];
    reject_reasons: string[];
    issues: Array<{
      code: string | null;
      label: string | null;
      level: string | null;
      reason: string | null;
      confidence: number | null;
      evidence: string | null;
    }>;
  } | null;
  evidence_frames: Array<{
    frame_id: number | string;
    frame_index: number | null;
    timestamp: number | null;
    blur_score: number | null;
    similarity: number | null;
    hit_label: string | null;
    similar_case_id: string | null;
    evidence_url: string | null;
  }>;
  similar_cases: Array<{
    source_id: string | null;
    label: string | null;
    similarity: number | null;
    reason: string | null;
    image_url?: string | null;
  }>;
  aggregation: Array<{ label: string; score: number }>;
  steps: Array<{ name: string; label: string; state: "done" | "current" | "waiting" | "failed"; duration_seconds: number | null }>;
}

interface RawKnowledgeItem {
  source_id: string;
  external_source_id: string | null;
  source_type: string;
  label: string | null;
  reason: string | null;
  status: string;
  frame_count: number;
  model_version: string | null;
  enabled: boolean;
  preview_url: string | null;
  created_at: string | null;
}

interface RawKnowledgeSummary {
  enabled: number;
  processing: number;
  disabled: number;
  failed: number;
  deleted?: number;
  model_version: string;
  collection: string;
}

interface RawKnowledgePage {
  items: RawKnowledgeItem[];
  summary: RawKnowledgeSummary | null;
}

interface RawSystemConfig {
  video: {
    min_duration_seconds: number;
    max_duration_seconds: number;
    max_file_size_mb: number;
    max_resolution: string;
    formats: string[];
  };
  frames: {
    min: number;
    max: number;
    blur_threshold: number;
    phash_distance: number;
    max_image_width: number;
  };
  vector_search: {
    collection: string;
    top_k: number;
    metric: string;
    similarity_threshold: number;
    strong_match_threshold: number;
  };
  qwen: {
    enabled: boolean;
    model: string;
    prompt_version: string;
    trigger_min_score: number;
    trigger_max_score: number;
    timeout_seconds: number;
    max_retries: number;
    max_concurrency: number;
    max_images: number;
    force_qwen_review: boolean;
  };
  audio: {
    enabled: boolean;
    required: boolean;
    asr_provider: string;
    asr_model: string;
    timeout_seconds: number;
    max_retries: number;
    sample_rate: number;
    channels: number;
  };
  ad: {
    enabled: boolean;
    required: boolean;
    sensitive_industries: string[];
    pre_review_industries: string[];
    prohibited_industries: string[];
    absolute_terms: string[];
    claim_promise_terms: string[];
    price_misleading_terms: string[];
  };
  labels: string[];
  health: SystemHealth[];
  draft_saved_at: string | null;
}

interface RawManualReviewPage {
  items: RawAuditDetail[];
  total: number;
}
