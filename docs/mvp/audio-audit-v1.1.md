# 智能视频审核系统音频审核补充设计 V1.1

## 背景

原 MVP 明确不包含 ASR。新增需求要求审核视频中的声音，因此 V1.1 在不改变视觉主链路的前提下增加音频审核闭环。

## 架构原则

- API 仍只负责上传、校验、落库和入队，不直接执行审核。
- 视频文件、音频文件和证据文件仍只存放在本地文件目录，不写入 PostgreSQL 或 Redis。
- 视觉链路、音频链路和 Qwen-VL 链路分队列执行：
  - `audit_queue`：视频解析、抽帧、CLIP、Milvus、视觉聚合与最终编排。
  - `audio_queue`：音轨提取、ASR、音频文本规则审核。
  - `qwen_queue`：Qwen-VL 图片复核。
- 音频审核结果进入最终决策层与视觉结果融合；高置信音频违规不能被视觉正常结论覆盖。
- 音频 ASR 或音频审核连续失败时：
  - `AUDIO_REQUIRED=true`：任务进入 `manual_review`。
  - `AUDIO_REQUIRED=false`：记录音频降级结果，继续使用视觉结论。

## MVP 落地范围

本次只实现最小闭环：

1. ffmpeg 从视频中提取标准音轨：`wav / mono / 16kHz`。
2. ASR 服务抽象，支持 `disabled` 与 `qwen_asr` provider。
3. 基于转写文本的关键词规则审核，输出结构化音频审核结果。
4. 保存音频资产、转写文本、证据片段、外部调用日志。
5. 最终决策融合视觉与音频结果。
6. API 和管理后台详情页展示音频审核结果。

本次不做：

- 音频向量库。
- 音乐版权指纹。
- 声纹识别。
- 说话人聚类。
- 实时音频审核。
- 全量视频送大模型。

## 新增数据

- `audit_audio`：每个视频一条音频审核记录，保存音频文件路径、ASR 文本、语言、音频审核结论和证据片段。
- `audio_call_log`：记录 ASR 调用状态、模型、耗时、重试次数和错误摘要。

## 新增配置

- `AUDIO_REVIEW_ENABLED`：是否启用音频审核。
- `AUDIO_REQUIRED`：有音轨时是否必须完成音频审核，默认 `true`；ASR 不可用时转人工，避免声音未审即放行。
- `AUDIO_ASR_PROVIDER`：`disabled` 或 `qwen_asr`，默认 `qwen_asr`，只有显式 `disabled` 才跳过声音审核。
- `AUDIO_ASR_MODEL`：默认 `qwen3-asr-flash`。
- `AUDIO_ASR_BASE_URL`：默认复用 DashScope OpenAI 兼容地址。
- `AUDIO_ASR_TIMEOUT_SECONDS`、`AUDIO_ASR_MAX_RETRIES`：ASR 超时和重试。
- `AUDIO_SAMPLE_RATE`、`AUDIO_CHANNELS`：提取音轨标准化参数。
- `AUDIO_RISK_KEYWORDS`：按标签配置的关键词字典。

## 决策优先级

最终决策层升级为：

人工复核 > Qwen-VL 高置信风险 > 音频高置信风险 > Qwen-VL 高置信正常 > 视觉规则聚合 > 系统降级

音频审核为 `need_human_review=true` 时，直接进入人工复核。
