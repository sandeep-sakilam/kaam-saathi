# Kaam-Saathi: one container, FastAPI + static frontend.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH

WORKDIR /app
# Optional build secret `ca`: an extra CA bundle for builds behind a TLS-inspecting proxy.
# Ordinary builds (Cloud Build, docker compose) do not need it.
ARG CA_HINT=/run/secrets/ca
RUN --mount=type=secret,id=ca,required=false \
    if [ -s "$CA_HINT" ]; then export PIP_CERT="$CA_HINT"; fi; pip install "uv>=0.4"

# Dependencies first for layer caching.
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=secret,id=ca,required=false \
    if [ -s "$CA_HINT" ]; then export SSL_CERT_FILE="$CA_HINT"; fi; \
    uv sync --frozen --no-dev --extra vertex --no-install-project

COPY kaam_saathi ./kaam_saathi
COPY agent ./agent
RUN --mount=type=secret,id=ca,required=false \
    if [ -s "$CA_HINT" ]; then export SSL_CERT_FILE="$CA_HINT"; fi; \
    uv sync --frozen --no-dev --extra vertex

# Build identity: pass --build-arg GIT_SHA=$(git rev-parse HEAD); Cloud Build passes $COMMIT_SHA.
ARG GIT_SHA=unknown
ENV GIT_SHA=${GIT_SHA} \
    PORT=8080

RUN useradd --create-home --uid 10001 app && mkdir -p /app/data && chown -R app /app/data
USER app

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8080') + '/health', timeout=4)"
CMD ["sh", "-c", "exec uvicorn kaam_saathi.main:app --host 0.0.0.0 --port ${PORT:-8080} --proxy-headers --forwarded-allow-ips='*' --ws-ping-interval 20"]
