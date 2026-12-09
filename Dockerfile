# Question paper creator: FastAPI + Claude + Typst, one container.
#
#   docker build -t question-paper .
#   docker run -p 8000:8000 --env-file .env -v qp-output:/app/output -v qp-data:/app/data question-paper
#   docker exec -it <container> python -m app.manage create-admin --mobile 98XXXXXXXX --name "Head Master"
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
    case "${TARGETARCH:-$(dpkg --print-architecture)}" in \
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

# Fonts ship in fonts/ (Noto Sans Bengali + Noto Sans, OFL) and are passed to typst with --font-path;
# Libertinus Serif for English papers is built into typst. No system font packages needed.
COPY --from=typst /usr/local/bin/typst /usr/local/bin/typst

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    OUTPUT_DIR=/app/output \
    DATABASE_PATH=/app/data/app.db \
    FORWARDED_ALLOW_IPS=127.0.0.1

WORKDIR /app
COPY requirements.txt .
# Lean install for small servers: no cache, no progress bar. (deploy.sh adds swap on low-memory servers too.)
RUN pip install --no-cache-dir --progress-bar off -r requirements.txt

COPY app ./app
COPY templates ./templates
COPY static ./static
COPY fonts ./fonts

RUN useradd --create-home --uid 10001 appuser \
 && mkdir -p /app/output /app/data \
 && chown appuser:appuser /app/output /app/data
USER appuser
# /app/data holds the accounts database: keep it on a persistent volume and back it up.
VOLUME ["/app/output", "/app/data"]

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4)"

# One worker on purpose: rate limits live in process memory (app/ratelimit.py).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--workers", "1"]
