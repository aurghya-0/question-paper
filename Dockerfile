# Question paper creator: FastAPI + Claude + Typst, one container.
#
#   docker build -t question-paper .
#   docker run -p 8000:8000 --env-file .env -v qp-output:/app/output question-paper
#
# Behind a reverse proxy (nginx, Caddy, a cloud load balancer), pass the proxy's address so rate limiting sees the
# real client IP:  -e FORWARDED_ALLOW_IPS=<proxy ip>   (uvicorn reads it; "*" only if the port isn't public).

# ---- typst binary -------------------------------------------------------------------------------
FROM debian:bookworm-slim AS typst
ARG TYPST_VERSION=0.15.1
ARG TARGETARCH
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl xz-utils \
 && rm -rf /var/lib/apt/lists/*
RUN set -eux; \
    case "${TARGETARCH:-amd64}" in \
      amd64) triple=x86_64-unknown-linux-musl ;; \
      arm64) triple=aarch64-unknown-linux-musl ;; \
      *) echo "unsupported arch: ${TARGETARCH}" >&2; exit 1 ;; \
    esac; \
    curl -fsSL "https://github.com/typst/typst/releases/download/v${TYPST_VERSION}/typst-${triple}.tar.xz" \
      | tar -xJ -C /tmp; \
    install -m 0755 "/tmp/typst-${triple}/typst" /usr/local/bin/typst; \
    typst --version

# ---- app ----------------------------------------------------------------------------------------
FROM python:3.12-slim

# fonts-noto-core provides Noto Serif/Sans Bengali, which the template uses first for Bengali papers.
# (Libertinus Serif for English papers is built into typst.)
RUN apt-get update \
 && apt-get install -y --no-install-recommends fonts-noto-core \
 && rm -rf /var/lib/apt/lists/*

COPY --from=typst /usr/local/bin/typst /usr/local/bin/typst

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    OUTPUT_DIR=/app/output \
    FORWARDED_ALLOW_IPS=127.0.0.1

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app
COPY templates ./templates
COPY static ./static
COPY fonts ./fonts

RUN useradd --create-home --uid 10001 appuser \
 && mkdir -p /app/output \
 && chown appuser:appuser /app/output
USER appuser
VOLUME ["/app/output"]

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4)"

# One worker on purpose: rate limits live in process memory (app/ratelimit.py).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--workers", "1"]
