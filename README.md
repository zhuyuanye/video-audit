# 智能视频审核系统 MVP

## 1. 项目目标与范围

本项目验证一条异步审核闭环：上传 1～60 秒短视频，服务解析视频、检测场景、抽取关键帧，使用 OpenCLIP 检索历史风险帧，再按需使用 Qwen-VL 对 1～3 张证据帧复核，并返回结构化结果。

MVP **明确不包含** Kafka、Flink、Kubernetes、StarRocks、OCR、ASR、YOLO、直播实时审核、Qwen-VL 私有化推理、多租户计费或万级生产吞吐。API 只接收、校验、落库、存文件和入队；审核工作全部由 Worker 异步执行。

### 职责分离

```text
客户端
  │ HTTP
  ▼
FastAPI API ──业务元数据/状态──► PostgreSQL
  │                              │
  ├─ audit_queue ──► audit worker ──解析/抽帧/CLIP/Milvus/聚合
  │                                      │
  ├─ qwen_queue ◄────────────────────────┘（仅疑难视频）
  │                 ▲
  │                 └── qwen-worker ── DashScope Qwen-VL
  │
  ├─► Redis：队列、任务信号和并发控制（不存视频或图片）
  ├─► 本地文件：/data/video-audit/uploads、frames、evidence、knowledge
  └─► Milvus：OpenCLIP 向量（不存业务文件）
```

PostgreSQL 保存业务元数据与审核结果，Milvus 保存向量，本地目录保存视频和图片；三者不互相替代。知识库和审核必须使用同一 `CLIP_MODEL_VERSION`。

## 2. 前置条件与首次配置

- Docker Desktop（包含 Docker Compose v2）
- Python 3.12；本地开发可使用 `uv` 或项目 `.venv`
- FFmpeg/`ffprobe`（Docker 镜像已安装；本地测试需要自行安装）

首次配置：

```bash
cp .env.example .env
# 编辑 .env：替换所有 CHANGE_ME，并填入真实 DASHSCOPE_API_KEY
```

真实 DashScope Key 只放在本机 `.env` 或密钥管理系统，绝不提交 Git、写入镜像、日志或 HTTP 响应。`.env.example` 只包含安全占位符。

## 3. Docker 启动、停止与健康检查

```bash
docker compose up -d --build
docker compose ps
docker compose logs -f api
docker compose logs -f worker qwen-worker
curl -fsS http://localhost:8000/health/live
curl -fsS http://localhost:8000/health/ready
```

`migrate` 和 `init-milvus` 是启动依赖的 one-shot 服务：前者执行 Alembic migration，后者初始化 `risk_frame_embeddings` Collection。`api`、`worker`、`qwen-worker` 依赖 migration、Milvus 初始化和 Redis 健康检查；`worker` 消费 `audit_queue`，`qwen-worker` 消费 `qwen_queue`。

停止但保留卷：

```bash
docker compose down
```

彻底删除 Compose 数据卷（PostgreSQL、Milvus、MinIO、etcd 数据都会丢失）：

```bash
docker compose down -v
```

执行 `down -v` 前必须备份数据库、向量库和 `./data`；它不是普通重启命令。

## 4. 配置说明

`.env.example` 与 `app/config.py`、`compose.yaml` 的默认值保持一致。常用配置如下：

| 配置 | 说明 | 默认/示例 |
| --- | --- | --- |
| `POSTGRES_USER/PASSWORD/DB` | PostgreSQL 登录信息 | 必须替换 `CHANGE_ME` |
| `MINIO_ROOT_USER/PASSWORD` | Milvus 内部 MinIO 凭据 | 必须替换 `CHANGE_ME` |
| `DASHSCOPE_API_KEY` | Qwen-VL API Key | 仅注入 `qwen-worker` |
| `QWEN_BASE_URL` / `QWEN_MODEL` | Qwen OpenAI 兼容地址和模型 | `qwen3-vl-plus` |
| `QWEN_ENABLED`、`QWEN_TIMEOUT_SECONDS` | Qwen 开关和超时 | `true`、`60` |
| `QWEN_MAX_RETRIES`、`QWEN_MAX_CONCURRENCY` | 重试次数、并发上限 | `3`、`5` |
| `QWEN_MAX_IMAGES` / `QWEN_MAX_OUTPUT_TOKENS` | 每次证据图数、输出 token | `3`、`1000` |
| `FORCE_QWEN_REVIEW` | 测试期强制复核 | `false` |
| `RISK_LABELS` | JSON 数组或逗号分隔标签 | `赌博,色情低俗,黑产广告,正常` |
| `CLIP_MODEL_NAME/PRETRAINED` | OpenCLIP 模型 | `ViT-B-32` / `openai` |
| `CLIP_MODEL_VERSION` | Milvus Collection 绑定的模型版本 | `ViT-B-32/openai:preprocess-v1:dim512:application_version=mvp-v1` |
| `MILVUS_COLLECTION` | 向量 Collection | `risk_frame_embeddings` |
| `MILVUS_TOP_K`、`MILVUS_SIMILARITY_THRESHOLD` | 检索数量、普通阈值 | `5`、`0.85` |
| `MILVUS_STRONG_MATCH_THRESHOLD` | 强匹配阈值 | `0.95` |
| `VIDEO_MAX_*` | 视频时长、大小、分辨率限制 | `1～60s`、`200MB`、`3840×2160` |
| `FRAMES_*` | 最大宽度、模糊/哈希阈值、帧数 | `1280`、`60`、`6`、`3～12` |
| `DATA_DIR` | 本地文件根目录 | `/data/video-audit` |

API 与普通 `worker` 不接收 `DASHSCOPE_API_KEY`；只有 `qwen-worker` 需要外部 Qwen 凭据。

## 5. API 快速示例

### 审核视频

```bash
curl -X POST http://localhost:8000/api/v1/audit/videos \
  -F 'file=@sample.mp4'

curl http://localhost:8000/api/v1/audit/tasks/<task_id>
curl http://localhost:8000/api/v1/audit/videos/<video_id>/result
curl -X POST http://localhost:8000/api/v1/audit/tasks/<task_id>/retry
```

上传成功立即返回 `202`，包含 `task_id`、`video_id` 和 `status`；不会同步执行 ffprobe、CLIP、Milvus 或 Qwen。只有 `failed`/`manual_review` 任务允许 retry；Qwen 阶段失败会重新进入 `qwen_queue`。

结果中的 `evidence_frames[].evidence_url` 是受控证据访问地址：

```bash
curl http://localhost:8000/api/v1/audit/videos/<video_id>/evidence/<uuid>.jpg
```

响应不会返回 `stored_path`、`file_path`、`image_path`、Key 或 Base64。

### 知识库

```bash
curl -X POST 'http://localhost:8000/api/v1/knowledge/images?label=赌博' \
  -F 'file=@risk.jpg'
curl -X POST 'http://localhost:8000/api/v1/knowledge/videos?label=色情低俗' \
  -F 'file=@risk.mp4'
curl 'http://localhost:8000/api/v1/knowledge/items?status=enabled&page=1&page_size=20'
curl -X PATCH http://localhost:8000/api/v1/knowledge/items/<source_id> \
  -H 'Content-Type: application/json' -d '{"enabled":false}'
```

知识库 `label` 必填，必须是 `RISK_LABELS` 中的非“正常”标签；视频格式和时长由 Worker 继续校验。PATCH 按 `source_id` 操作，并入队执行向量启停，不在 API 进程直接更新 Milvus。

## 6. 测试与验证

```bash
.venv/bin/python -m pytest tests/unit tests/integration -q
RUN_E2E=1 .venv/bin/python -m pytest tests -q
.venv/bin/python -m compileall -q app scripts migrations
docker compose --env-file .env.example config -q
docker compose up -d --build
curl -fsS http://localhost:8000/health/ready
```

`RUN_E2E=1` 启用 media E2E：使用真实视频验证媒体处理链路；它不等同于 Compose 业务闭环。完整 Compose E2E 的运行命令为：

```bash
RUN_FULL_E2E=1 .venv/bin/python -m pytest tests/e2e/test_full_compose_e2e.py -q
```

该测试会自行通过 Docker Compose 创建并清理独立的测试基础设施，不要求用户预先启动普通 Compose；测试使用专用数据库、Collection 和数据目录，避免污染开发数据。自动测试不会默认真实调用 DashScope；外部 Qwen 失败、超时和 `manual_review` 仍需 mock 或受控联调验证。

## 7. 运维脚本安全使用

知识库导入、清理和 benchmark 脚本涉及真实文件、向量和数据库。执行前先看帮助，并优先 dry-run：

```bash
python scripts/import_knowledge.py --help
python scripts/import_knowledge.py <dir> --label 赌博 --reason "违规样例"
python scripts/import_knowledge.py <dir> --label 赌博 --reason "违规样例" --apply
python scripts/cleanup_files.py
python scripts/cleanup_files.py --apply
python scripts/benchmark.py --help
python scripts/benchmark.py <video>
```

`import_knowledge.py` 默认 dry-run，仅预览待导入内容；只有追加 `--apply` 才会写入。`--label` 与 `--reason` 必填，脚本没有 `--dry-run` 参数。`cleanup_files.py` 默认 dry-run，只有确认清单后才使用 `--apply` 删除。benchmark 使用位置参数视频路径，不支持 `--include-ai`，不会发送视频或密钥到外部服务。禁止在未备份的生产目录直接使用清理 `--apply`，也不得让 benchmark 指向生产队列或 Collection。

## 8. 故障排查

- **Docker daemon**：`docker info` 失败时先启动 Docker Desktop；再检查 `docker compose ps` 和对应服务日志。
- **MinIO tag/启动失败**：检查 `milvus-minio` 镜像 tag、健康检查和凭据；Milvus 依赖其可用。
- **Redis 依赖**：确认 `redis` 为 healthy，API、worker 和 qwen-worker 使用同一 Redis URL/网络。
- **Milvus init 失败**：查看 `init-milvus`、`milvus-standalone`、etcd、MinIO 日志；确认 Collection 名称和 `CLIP_MODEL_VERSION` 未漂移。
- **Qwen 失败**：检查仅 qwen-worker 的 Key、Base URL、超时和 DashScope 配额。连续失败按策略重试，最终进入 `manual_review`，绝不会自动判定为正常。
- **ready 失败**：分别检查 PostgreSQL、Redis、Milvus Collection 和 `/data/video-audit` 可写性；`live` 只代表 API 进程存活。

## 9. 安全与已知限制

- 文件永不写入 PostgreSQL/Redis；向量不存业务图片；路径使用 UUID，并拒绝路径穿越。
- CLIP 先筛选，Qwen-VL 只接收疑难视频的 1～3 张证据帧，不发送全量视频。
- 不要把 `CHANGE_ME` 带入生产；PostgreSQL、MinIO 凭据和 DashScope Key 必须使用强随机值和安全存储。
- MVP 尚未提供认证、细粒度授权、租户隔离和生产级高可用；证据 URL 应置于受控网络边界。
- 真实视频、OpenCLIP 权重、Milvus 数据以及外部 Qwen 调用的测试会产生资源、网络和费用影响；上线前必须分别进行容量、权限、失败恢复和数据保留验证。
