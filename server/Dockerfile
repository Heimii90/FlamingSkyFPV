# FlamingSkyFPV 后端镜像 —— 腾讯云开发 CloudBase 云托管（CloudBase Run）
# 部署时「目标目录」选 server/，「端口」填 8080。
FROM python:3.11-slim

# 时区设为上海，避免日志/时间戳偏差
ENV TZ=Asia/Shanghai \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
RUN ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && echo $TZ > /etc/timezone

WORKDIR /app

# 先只拷依赖清单，利用 Docker 层缓存
COPY requirements.txt .
RUN pip install --no-cache-dir -i https://mirrors.cloud.tencent.com/pypi/simple \
    -r requirements.txt

# 拷贝后端源码（.dockerignore 已排除 data.db / __pycache__）
COPY app.py .

# 云托管在部署参数里填的端口必须与此一致
EXPOSE 8080

# 监听 0.0.0.0（容器内所有网卡），端口 8080
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080"]
