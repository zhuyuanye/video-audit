# 智能视频审核系统 MVP

## 1. 项目目标与范围

本项目验证一条异步审核闭环：上传 1～60 秒短视频，服务解析视频、检测场景、抽取关键帧，使用 OpenCLIP 检索历史风险帧，同时按需提取音轨做 ASR/文本规则审核，再使用 Qwen-VL 对 1～3 张证据帧复核，并返回结构化结果。

V1.1 已加入音频审核最小闭环；系统仍 **明确不包含** Kafka、Flink、Kubernetes、StarRocks、OCR、YOLO、直播实时审核、Qwen-VL 私有化推理、多租户计费或万级生产吞吐。API 只接收、校验、落库、存文件和入队；审核工作全部由 Worker 异步执行。

### 职责分离

```text
客户端
  │ HTTP
  ▼
FastAPI API ──业务元数据/状态──► PostgreSQL
  │                              │
  ├─ audit_queue ──► audit worker ──解析/抽帧/CLIP/Milvus/聚合/最终编排
  │                                      │
  ├─ audio_queue ◄───────────────────────┤（有音轨且启用音频审核）
  │                 │                    │
  │                 └── audio-worker ── FFmpeg 音轨提取 / ASR / 文本规则
  │                                      │
  ├─ qwen_queue ◄────────────────────────┘（仅疑难视频）
  │                 ▲
  │                 └── qwen-worker ── DashScope Qwen-VL
  │
  ├─► Redis：队列、任务信号和并发控制（不存视频、音频或图片）
  ├─► 本地文件：DATA_DIR/uploads、audio、frames、evidence、knowledge
  └─► Milvus：OpenCLIP 向量（不存业务文件）
```

PostgreSQL 保存业务元数据与审核结果，Milvus 保存向量，本地目录保存视频、音频和图片；三者不互相替代。开发环境本机 `DATA_DIR` 固定为 `./data`，容器 app profile 内部路径为 `/data/video-audit`。知识库和审核必须使用同一 `CLIP_MODEL_VERSION`。

## 2. 前置条件与首次配置

- Docker Desktop（包含 Docker Compose v2）
- Python 3.12；本地开发可使用 `uv` 或项目 `.venv`
- FFmpeg/`ffprobe`（Docker 镜像已安装；本地测试需要自行安装）

首次配置：

```bash
cp .env.example .env
# 编辑 .env：仅填入真实 DASHSCOPE_API_KEY；其他中间件端口和账号保持固定开发值
```

真实 DashScope Key 只放在本机 `.env` 或密钥管理系统，绝不提交 Git、写入镜像、日志或 HTTP 响应。`.env.example` 只包含安全占位符。

### 当前完整启动命令（本地开发）

下面是当前推荐的完整本地开发启动方式：Docker 只跑中间件，API、三个 worker 和前端在本机运行。第一次启动或依赖变化时先执行依赖安装；后续日常启动可以从 `docker compose up -d` 开始。

```bash
# 0. 依赖安装（首次或依赖变化时执行）
.venv/bin/pip install -r requirements.txt
cd frontend
npm install
cd ..

# 1. 启动 Docker 中间件：PostgreSQL / Redis / Milvus / etcd / MinIO
docker compose up -d
docker compose ps

# 2. 初始化或升级数据库与 Milvus Collection
.venv/bin/alembic upgrade head
.venv/bin/python scripts/init_milvus.py
```

下面 5 个常驻进程需要分别开 5 个终端保持运行：

```bash
# 终端 1：FastAPI
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

```bash
# 终端 2：主审核队列，包含 ffprobe / 抽帧 / CLIP / Milvus / 聚合 / 广告规则编排
OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES .venv/bin/rq worker --url redis://localhost:56379/0 audit_queue < /dev/null
```

```bash
# 终端 3：音频审核队列，包含音轨提取 / ASR / 声音文本规则
OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES .venv/bin/rq worker --url redis://localhost:56379/0 audio_queue < /dev/null
```

```bash
# 终端 4：Qwen-VL 复核队列
OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES .venv/bin/rq worker --url redis://localhost:56379/0 qwen_queue < /dev/null
```

```bash
# 终端 5：前端
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173
```

启动后访问：

```bash
curl -fsS http://localhost:8000/health/live
curl -fsS http://localhost:8000/health/ready
open http://127.0.0.1:5173
```

如果要完整容器化运行 API 和 worker，而不是本机运行进程，使用：

```bash
docker compose --profile app up -d --build
docker compose --profile app ps
```

## 3. 固定本地开发环境

本项目固定为：**除前端、API、worker、audio-worker、qwen-worker 外，所有中间件都通过 Docker Compose 启动**。不要让本项目连接本机 PostgreSQL、Redis 或本机 Milvus；本机服务只连接下表中的 Docker 暴露端口。

| 组件 | Docker 服务 | 本机固定地址 | 说明 |
| --- | --- | --- | --- |
| PostgreSQL | `postgres` | `localhost:55432` | 业务元数据、任务状态、审核结果 |
| Redis | `redis` | `localhost:56379` | `audit_queue`、`audio_queue`、`qwen_queue`、任务信号与并发控制 |
| Milvus Standalone | `milvus-standalone` | `localhost:19530` | OpenCLIP 向量检索 |
| Milvus health | `milvus-standalone` | `localhost:19091` | Milvus 健康检查端口 |
| etcd | `milvus-etcd` | 不暴露到本机 | Milvus 内部依赖 |
| MinIO | `milvus-minio` | 不暴露到本机 | Milvus 内部对象存储，不存业务视频/图片 |

### 进程说明与启动顺序

本地开发时，长期运行的进程分为 Docker 中间件和本机业务进程。上传接口只负责落库和投递队列，真正的视频审核由 worker 异步执行；如果只启动 API 和前端，任务会停留在 `pending`。

| 启动顺序 | 进程/服务 | 运行位置 | 作用 |
| --- | --- | --- | --- |
| 1 | `postgres` / `redis` / `milvus-standalone` / `milvus-etcd` / `milvus-minio` | Docker | 固定中间件环境：PostgreSQL 存业务数据，Redis 存 RQ 队列，Milvus 存 CLIP 向量；etcd/MinIO 仅供 Milvus 内部使用 |
| 2 | `alembic upgrade head` | 本机一次性命令 | 初始化或升级 PostgreSQL 表结构 |
| 3 | `scripts/init_milvus.py` | 本机一次性命令 | 创建并加载 Milvus Collection：`risk_frame_embeddings` |
| 4 | `uvicorn app.main:app` | 本机常驻进程 | FastAPI API：上传、查询任务、查询结果、知识库、人工复核、健康检查；不直接执行审核 |
| 5 | `rq worker audit_queue` | 本机常驻进程 | 主审核 worker：ffprobe、场景检测、抽帧、质量过滤、CLIP 向量化、Milvus 检索、聚合判断；知识库入库也走该队列 |
| 6 | `rq worker audio_queue` | 本机常驻进程 | Audio worker：有音轨时提取标准 wav、调用 ASR、执行音频文本规则审核，并回到主审核链路 |
| 7 | `rq worker qwen_queue` | 本机常驻进程 | Qwen worker：调用 DashScope Qwen-VL 对 1～3 张证据帧复核，并写入最终结果 |
| 8 | `npm run dev` | 本机常驻进程 | React/Vite 前端页面 |

启动 Docker 中间件：

```bash
docker compose up -d
docker compose ps
```

初始化数据库和 Milvus Collection：

```bash
.venv/bin/alembic upgrade head
.venv/bin/python scripts/init_milvus.py
```

启动本机后端服务。下面四条命令需要分别在四个终端中保持运行：

```bash
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES .venv/bin/rq worker --url redis://localhost:56379/0 audit_queue < /dev/null
OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES .venv/bin/rq worker --url redis://localhost:56379/0 audio_queue < /dev/null
OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES .venv/bin/rq worker --url redis://localhost:56379/0 qwen_queue < /dev/null
```

启动本机前端：

```bash
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173
```

健康检查：

```bash
curl -fsS http://localhost:8000/health/live
curl -fsS http://localhost:8000/health/ready
```

`docker compose up -d` 默认只启动中间件。仅在需要完整容器化业务服务或运行 full E2E 时，显式使用：

```bash
docker compose --profile app up -d --build
```

`migrate` 和 `init-milvus` 在 `app` profile 中作为 one-shot 服务执行：前者执行 Alembic migration，后者初始化 `risk_frame_embeddings` Collection。`api`、`worker`、`audio-worker`、`qwen-worker` 依赖 migration、Milvus 初始化和 Redis 健康检查；`worker` 消费 `audit_queue`，`audio-worker` 消费 `audio_queue`，`qwen-worker` 消费 `qwen_queue`。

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
| `POSTGRES_PORT` / `REDIS_PORT` / `MILVUS_PORT` | Docker 中间件固定本机端口 | `55432` / `56379` / `19530` |
| `POSTGRES_USER/PASSWORD/DB` | PostgreSQL 登录信息 | `audit` / `audit` / `video_audit` |
| `MINIO_ROOT_USER/PASSWORD` | Milvus 内部 MinIO 凭据 | `milvusadmin` / `milvusadmin` |
| `DATABASE_URL` / `REDIS_URL` / `MILVUS_URI` | 本机 API/worker 连接 Docker 中间件 | `localhost:55432` / `localhost:56379` / `localhost:19530` |
| `DASHSCOPE_API_KEY` | DashScope API Key | 仅注入 `audio-worker` / `qwen-worker` |
| `QWEN_BASE_URL` / `QWEN_MODEL` | Qwen OpenAI 兼容地址和模型 | `qwen3-vl-plus` |
| `QWEN_ENABLED`、`QWEN_TIMEOUT_SECONDS` | Qwen 开关和超时 | `true`、`60` |
| `QWEN_MAX_RETRIES`、`QWEN_MAX_CONCURRENCY` | 重试次数、并发上限 | `3`、`5` |
| `QWEN_MAX_IMAGES` / `QWEN_MAX_OUTPUT_TOKENS` | 每次证据图数、输出 token | `3`、`1000` |
| `FORCE_QWEN_REVIEW` | 测试期强制复核 | `false` |
| `AUTO_KNOWLEDGE_*` | 违规证据帧自动沉淀知识库、Qwen 最低置信度、是否必须人工确认 | `true`、`0.85`、`false` |
| `AUDIO_REVIEW_ENABLED` / `AUDIO_REQUIRED` | 音频审核开关、有音轨时是否必须完成音频审核 | `true` / `true` |
| `AUDIO_ASR_PROVIDER` / `AUDIO_ASR_MODEL` | ASR provider 与模型；默认真正执行 Qwen-ASR，可显式设为 `disabled` 跳过 | `qwen_asr` / `qwen3-asr-flash` |
| `AUDIO_RISK_KEYWORDS` | 音频转写文本风险关键词字典 | JSON 对象 |
| `AD_REVIEW_ENABLED` / `AD_REQUIRED` | 广告投放审核开关、广告资料是否必填 | `true` / `true` |
| `AD_SENSITIVE_INDUSTRIES` / `AD_PRE_REVIEW_INDUSTRIES` | 敏感行业、需要前置审查的行业 | JSON 数组或逗号分隔字符串 |
| `AD_PROHIBITED_INDUSTRIES` | 禁投行业，命中后规则拒审 | `烟草,电子烟` |
| `AD_ABSOLUTE_TERMS` / `AD_CLAIM_PROMISE_TERMS` / `AD_PRICE_MISLEADING_TERMS` | 绝对化用语、功效收益承诺、价格优惠核验关键词 | JSON 数组或逗号分隔字符串 |
| `RISK_LABELS` | JSON 数组或逗号分隔标签 | `夸大宣传,资质缺失,特殊行业前置审查缺失,禁投行业,绝对化用语,功效收益承诺,价格优惠误导,广告可识别性不足,落地页不一致,违背社会良好风尚,无科学事实依据,性感低俗,暴恐,正常` |
| `CLIP_MODEL_NAME/PRETRAINED` | OpenCLIP 模型 | `ViT-B-32` / `openai` |
| `CLIP_MODEL_VERSION` | Milvus Collection 绑定的模型版本 | `ViT-B-32/openai:preprocess-v1:dim512:application_version=mvp-v1` |
| `MILVUS_COLLECTION` | 向量 Collection | `risk_frame_embeddings` |
| `MILVUS_TOP_K`、`MILVUS_SIMILARITY_THRESHOLD` | 检索数量、普通阈值 | `5`、`0.85` |
| `MILVUS_STRONG_MATCH_THRESHOLD` | 强匹配阈值 | `0.95` |
| `VIDEO_MAX_*` | 视频时长、大小、分辨率限制 | `1～60s`、`200MB`、`3840×2160` |
| `FRAMES_*` | 最大宽度、模糊/哈希阈值、帧数 | `1280`、`60`、`6`、`3～12` |
| `DATA_DIR` | 本机 API/worker 文件根目录 | `./data` |

API 与普通 `worker` 不接收 `DASHSCOPE_API_KEY`；只有 `audio-worker` 和 `qwen-worker` 需要外部模型凭据。默认 `AUDIO_ASR_PROVIDER=qwen_asr` 且 `AUDIO_REQUIRED=true`，有音轨的视频会进入音频提取、ASR 转写和关键词审核；有音轨但 ASR 不可用会进入人工复核。只有显式设置 `AUDIO_ASR_PROVIDER=disabled` 且关闭必审策略时，音频记录才会标记为跳过。

## 5. API 快速示例

### 审核视频

```bash
curl -X POST http://localhost:8000/api/v1/audit/videos \
  -F 'file=@sample.mp4' \
  -F 'advertiser_id=adv_001' \
  -F 'product_name=品牌食品' \
  -F 'industry_category=食品' \
  -F 'landing_page_url=https://landing.example/campaign' \
  -F 'target_audience=成人' \
  -F 'ad_title=品牌食品推广' \
  -F 'qualification_status=provided' \
  -F 'pre_review_status=not_required'

curl http://localhost:8000/api/v1/audit/tasks/<task_id>
curl http://localhost:8000/api/v1/audit/videos/<video_id>/result
curl -X POST http://localhost:8000/api/v1/audit/tasks/<task_id>/retry
```

上传成功立即返回 `202`，包含 `task_id`、`video_id` 和 `status`；不会同步执行 ffprobe、CLIP、Milvus、ASR 或 Qwen。只有 `failed`/`manual_review` 任务允许 retry；音频阶段失败可重新进入 `audio_queue`，Qwen 阶段失败会重新进入 `qwen_queue`。

结果中的 `evidence_frames[].evidence_url` 是受控证据访问地址：

```bash
curl http://localhost:8000/api/v1/audit/videos/<video_id>/evidence/<uuid>.jpg
```

响应不会返回 `stored_path`、`file_path`、`image_path`、Key 或 Base64。

### 知识库

```bash
curl -X POST 'http://localhost:8000/api/v1/knowledge/images?label=夸大宣传' \
  -F 'file=@risk.jpg'
curl -X POST 'http://localhost:8000/api/v1/knowledge/videos?label=性感低俗' \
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
docker compose up -d
.venv/bin/alembic upgrade head
.venv/bin/python scripts/init_milvus.py
# 另起终端启动 API 后再执行 ready 检查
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
python scripts/import_knowledge.py <dir> --label 夸大宣传 --reason "违规样例"
python scripts/import_knowledge.py <dir> --label 夸大宣传 --reason "违规样例" --apply
python scripts/cleanup_files.py
python scripts/cleanup_files.py --apply
python scripts/benchmark.py --help
python scripts/benchmark.py <video>
```

`import_knowledge.py` 默认 dry-run，仅预览待导入内容；只有追加 `--apply` 才会写入。`--label` 与 `--reason` 必填，脚本没有 `--dry-run` 参数。`cleanup_files.py` 默认 dry-run，只有确认清单后才使用 `--apply` 删除。benchmark 使用位置参数视频路径，不支持 `--include-ai`，不会发送视频或密钥到外部服务。禁止在未备份的生产目录直接使用清理 `--apply`，也不得让 benchmark 指向生产队列或 Collection。

## 8. 故障排查

- **Docker daemon**：`docker info` 失败时先启动 Docker Desktop；再检查 `docker compose ps` 和对应服务日志。
- **MinIO tag/启动失败**：检查 `milvus-minio` 镜像 tag、健康检查和凭据；Milvus 依赖其可用。
- **固定中间件端口**：本项目只连接 Docker 暴露的 `localhost:55432`、`localhost:56379`、`localhost:19530`；不要用本机默认 `5432` 或 `6379` 判断项目状态。
- **Redis 依赖**：确认 Docker Compose 中的 `redis` 为 healthy，API、worker、audio-worker 和 qwen-worker 使用同一 Redis URL/网络。
- **Milvus init 失败**：查看 `init-milvus`、`milvus-standalone`、etcd、MinIO 日志；确认 Collection 名称和 `CLIP_MODEL_VERSION` 未漂移。
- **Qwen 失败**：检查仅 qwen-worker 的 Key、Base URL、超时和 DashScope 配额。连续失败按策略重试，最终进入 `manual_review`，绝不会自动判定为正常。
- **音频任务停在 audio_reviewing**：确认 `audio_queue` worker 已启动；若启用 `qwen_asr`，还要检查 audio-worker 的 DashScope Key、ASR Base URL、超时和配额。
- **ready 失败**：分别检查 PostgreSQL、Redis、Milvus Collection 和 `/data/video-audit` 可写性；`live` 只代表 API 进程存活。

## 9. 安全与已知限制

- 文件永不写入 PostgreSQL/Redis；向量不存业务图片；路径使用 UUID，并拒绝路径穿越。
- CLIP/Milvus 先筛选；命中疑难区间或知识库无命中时，Qwen-VL 只接收 1～3 张证据帧复核，不发送全量视频。
- 音频文件只保存到 `DATA_DIR/audio`，结果接口只返回转写文本和片段证据，不返回内部音频路径。
- 不要把 `CHANGE_ME` 带入生产；PostgreSQL、MinIO 凭据和 DashScope Key 必须使用强随机值和安全存储。
- MVP 尚未提供认证、细粒度授权、租户隔离和生产级高可用；证据 URL 应置于受控网络边界。
- 真实视频、OpenCLIP 权重、Milvus 数据以及外部 Qwen 调用的测试会产生资源、网络和费用影响；上线前必须分别进行容量、权限、失败恢复和数据保留验证。
