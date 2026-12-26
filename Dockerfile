# syntax=docker/dockerfile:1
# Multi-stage build: install deps in builder, ship only runtime files in final.
# Comments are ASCII-only (project rule: non-.py config files must be pure ASCII).
FROM python:3.11-slim AS builder
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
# Primary index: Aliyun mirror (well-synced, fast in China).
# Fallback: official PyPI, so any package not yet mirrored still resolves.
# Host's own pip is unaffected; this only runs inside the image build.
RUN pip install --no-cache-dir --timeout 120 -r requirements.txt \
    -i https://mirrors.aliyun.com/pypi/simple/ \
    --extra-index-url https://pypi.org/simple/ \
    --trusted-host mirrors.aliyun.com

# ---- Runtime stage ----
FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app
WORKDIR /app
COPY --from=builder /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin
COPY . .
# Normalize line endings for shell scripts (Windows editors may save them as CRLF,
# which breaks bash). Keep images runnable regardless of host OS.
RUN sed -i 's/\r$//' deploy/entrypoint.sh 2>/dev/null || true \
 && chmod +x deploy/entrypoint.sh
EXPOSE 8000
ENTRYPOINT ["deploy/entrypoint.sh"]