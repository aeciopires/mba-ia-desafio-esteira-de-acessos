# syntax=docker/dockerfile:1
# Image for the Nimbus access pipeline API and the Nimbus simulators.
# Multi-arch: linux/amd64 and linux/arm64 (Ubuntu 22.04/24.04/26.04 amd64, macOS amd64/arm64 via Colima).
ARG PYTHON_IMAGE=python:3.12.16-slim-trixie
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.13.10

FROM ${UV_IMAGE} AS uv

FROM ${PYTHON_IMAGE}
ARG VERSION=0.0.0
LABEL org.opencontainers.image.title="nimbus-access-pipeline" \
      org.opencontainers.image.description="Esteira de acessos da Nimbus (Google ADK)" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.licenses="Apache-2.0"

COPY --from=uv /uv /uvx /usr/local/bin/
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PYTHONUNBUFFERED=1 \
    PATH=/app/.venv/bin:$PATH

WORKDIR /app
# Dependencies first, for layer caching.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY VERSION ./
COPY nimbus ./nimbus
COPY dados ./dados
COPY access_pipeline ./access_pipeline
COPY docker/gateway ./docker/gateway
RUN uv sync --frozen --no-dev \
    && mkdir -p /app/var && chmod 0777 /app/var \
    && useradd --uid 1000 --create-home app

USER 1000
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=5 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)" || exit 1
CMD ["access-pipeline-api", "--host", "0.0.0.0", "--port", "8000"]
