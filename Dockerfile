FROM python:3.13-slim
ARG TRADINGAGENTS_RELEASE=0.7.1

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

RUN pip install --no-cache-dir \
    "https://github.com/TauricResearch/TradingAgents/archive/refs/tags/v${TRADINGAGENTS_RELEASE}.tar.gz" \
    "mcp[cli]>=1.26,<2"

COPY server.py /app/server.py
COPY job_runner.py /app/job_runner.py

RUN useradd -u 1000 -m -s /usr/sbin/nologin cloud9 \
    && mkdir -p /data/jobs /data/results /data/cache /data/memory \
    && chown -R 1000:1000 /data /app

USER 1000:1000

EXPOSE 18770
ENTRYPOINT ["python", "/app/server.py"]
LABEL com.cloud9.builder="GitHub-Actions" \
 org.opencontainers.image.source="https://github.com/GodsQuantum/Cloud9-TradingAgents-MCP" \
 org.opencontainers.image.vendor.source="https://github.com/TauricResearch/TradingAgents" \
 org.opencontainers.image.version="$TRADINGAGENTS_RELEASE"
