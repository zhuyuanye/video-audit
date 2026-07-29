# 智能视频审核系统 MVP 镜像
FROM python:3.12-slim

# 安装 ffmpeg（含 ffprobe）并清理 apt 缓存
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# open_clip v3 走 HF Hub，权重落数据卷持久化；构建期不下载
ENV HF_HOME=/data/video-audit/models/clip \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# 先装 CPU 版 torch/torchvision，避免拉取 CUDA 大轮子
RUN pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu

# 再安装其余依赖
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# 拷贝源码
COPY . /app

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]