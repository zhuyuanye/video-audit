# AGENTS.md

## 仓库现状

- 当前仓库**只有规划文档，没有任何代码**、构建配置或 CI，也尚未初始化 git。不要搜索不存在的代码。
- 全部内容是 `docs/mvp/` 下两份 .docx：产品需求（PRD）和架构设计。**架构设计文档是所有技术决策的唯一事实来源**，动手实现前先读它。

## 阅读文档的方式

- .docx 无法被文本工具直接读取。macOS 下用 `textutil -convert txt -output /tmp/xxx.txt "<file>.docx"` 转换后再读。
- 文档、用户沟通均使用中文；代码标识符用英文，注释可用中文。

## 项目概述

智能视频审核系统 MVP：上传 10～60 秒短视频 → ffprobe 解析 → PySceneDetect 场景检测 + FFmpeg 抽帧 → OpenCLIP 向量 → Milvus 检索历史违规案例 → 帧级聚合 → 选 1～3 张证据帧 → Qwen-VL API 复核 → 结构化审核结果。

技术栈已由架构文档锁定，不要替换：FastAPI + Redis 队列（RQ 或 Celery）+ 独立 Worker + PostgreSQL + Milvus Standalone + FFmpeg/PySceneDetect + OpenCLIP(ViT-B-32/openai) + Qwen-VL（`qwen3-vl-plus`，DashScope，OpenAI 兼容 SDK）+ 本地文件存储 + Docker Compose。

## 代码落地约定

- 代码直接放**仓库根目录**（`app/`、`compose.yaml`、`Dockerfile` 等）；架构文档第 14 节项目树中的 `video-audit-mvp/` 即指本仓库。
- 目录结构按架构文档第 14 节执行：`app/{api,workers,services,repositories,models,schemas,utils}` + `migrations/` + `scripts/` + `tests/{unit,integration,fixtures}`。

## 不可违背的架构约束

- API 服务只做接收/校验/查询，**绝不直接执行审核**；审核全部在 Worker 异步执行，上传接口立即返回 task_id。
- 两条队列必须分开：`audit_queue`（解析/抽帧/CLIP/检索/聚合）与 `qwen_queue`（Qwen-VL 调用），防止外部 API 超时阻塞视频处理。
- 视频/图片文件**永不写入 PostgreSQL 或 Redis**。职责分离：业务数据 → PostgreSQL，向量 → Milvus，文件 → 本地目录 `/data/video-audit/`（实际文件名用 UUID，防路径穿越），任务进度/队列/信号量 → Redis。Milvus 内部 MinIO 不存业务文件。
- CLIP 先筛，Qwen-VL 只对疑难视频按需调用（每次 1～3 张证据帧）；**禁止全量视频送大模型**。
- 知识库入库与审核检索必须用同一 CLIP 模型和预处理；Milvus Collection（`risk_frame_embeddings`）绑定模型版本，不同维度/版本禁止混写，模型升级必须新建 Collection。
- 任务必须幂等：task_id 唯一、步骤级状态落库（`task_step_log`）、重试跳过已完成步骤、DB 唯一约束、Milvus 稳定主键。
- Qwen-VL 连续失败（指数退避、最多 3 次）后任务置 `manual_review`，**绝不自动判正常**。
- 决策优先级：人工复核 > Qwen-VL 高置信 > 规则聚合 > 系统降级。

## MVP 范围红线（明确不做，不要引入）

Kafka、Flink、Kubernetes、StarRocks、OCR、ASR、YOLO、直播实时审核、Qwen-VL 私有化推理、多租户计费、每小时万级生产吞吐。MVP 只验证业务闭环，不为未来大规模需求过度设计。

## 已定关键参数（架构文档已定，改动需先改文档）

- 视频限制：1～60 秒、≤200MB、≤3840×2160；每视频关键帧 3～12 张。
- 场景检测：PySceneDetect ContentDetector，`threshold=27.0`，`minimum_scene_length_frames=15`。
- 帧处理：JPEG、最大宽 1280px、模糊阈值（拉普拉斯方差）60、感知哈希去重距离 ≤6。
- 检索：COSINE、`top_k=5`、相似度阈值 0.85、强匹配阈值 0.95；知识库小（1万～10万帧）时索引用 FLAT 或 HNSW。
- Qwen-VL 触发：聚合分 <0.75 规则判正常不调用；0.75～0.95 调用；>0.95 且多帧一致可规则直判。测试期可开 `force_qwen_review=true`。
- Qwen-VL 输出必须校验：合法 JSON、字段齐全、`confidence∈[0,1]`、`label` 在标签字典内；格式错误自动重试。

## 密钥与日志

- `DASHSCOPE_API_KEY`、`QWEN_BASE_URL` 等只走环境变量；禁止写进代码、提交版本库、打印日志、返回前端。
- 日志用结构化 JSON（含 task_id/video_id/step/duration_ms），禁止记录 API Key、DB 密码、完整 Base64 图片。

## 健康检查与测试要求

- API 提供 `GET /health/live`（仅进程存活）与 `GET /health/ready`（检查 PostgreSQL/Redis/Milvus/文件目录）；就绪检查不实际调用 Qwen-VL。
- 测试分层见架构文档第 15 节：单元测试覆盖抽帧/过滤/聚合/校验逻辑，集成测试覆盖 PG/Redis/Milvus/FFmpeg/Qwen 模拟调用，端到端用真实视频跑完整链路（含损坏视频、无有效帧、外部 API 失败场景）。
