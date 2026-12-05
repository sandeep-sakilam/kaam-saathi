# Kaam-Saathi: one container, FastAPI + static frontend.
# Builds with the classic builder too (Cloud Build's default docker step, DOCKER_BUILDKIT=0):
# no `RUN --mount`, no other BuildKit-only syntax.

# ---------------------------------------------------------------- build stage
FROM python:3.12-slim AS build

ENV PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv

WORKDIR /app

# Optional, local only: an extra CA bundle for builds behind a TLS-inspecting proxy.
# Put it at docker/ca/extra-ca.pem (git-ignored). In a clean checkout, Cloud Build and
# `docker compose up`, that folder holds only its README, so nothing changes. The file
# exists only in this build stage: the runtime image copies the virtualenv, not the cert.
COPY docker/ca/ /tmp/ca/
RUN if [ -s /tmp/ca/extra-ca.pem ]; then export PIP_CERT=/tmp/ca/extra-ca.pem; fi; \
    pip install "uv>=0.4"

# Dependencies first for layer caching.
COPY pyproject.toml uv.lock README.md ./
RUN if [ -s /tmp/ca/extra-ca.pem ]; then export SSL_CERT_FILE=/tmp/ca/extra-ca.pem; fi; \
    uv sync --frozen --no-dev --extra vertex --no-install-project

COPY kaam_saathi ./kaam_saathi
COPY agent ./agent
RUN if [ -s /tmp/ca/extra-ca.pem ]; then export SSL_CERT_FILE=/tmp/ca/extra-ca.pem; fi; \
    uv sync --frozen --no-dev --extra vertex

# -------------------------------------------------------------- runtime stage
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH=/opt/venv/bin:$PATH

WORKDIR /app
COPY --from=build /opt/venv /opt/venv
COPY --from=build /app/kaam_saathi /app/kaam_saathi
COPY --from=build /app/agent /app/agent
COPY --from=build /app/pyproject.toml /app/README.md /app/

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
