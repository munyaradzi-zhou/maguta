# syntax=docker/dockerfile:1.7
# The Maguta web service: question page, API and brief. Neo4j, Qdrant and the model are
# reached over the network; their addresses and keys come from the environment at run time.
FROM python:3.12-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
# LightGBM needs the OpenMP runtime
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_NO_CACHE=1 \
    PYTHONUNBUFFERED=1 PATH="/app/.venv/bin:$PATH"
WORKDIR /app

# Behind an HTTPS inspecting proxy or antivirus, pass its root certificate for the build only:
#   docker build --secret id=extra_ca,src=<root.pem> .   (it is not kept in the image)
COPY <<'SH' /usr/local/bin/uv-sync
#!/bin/sh
set -e
if [ -s /run/secrets/extra_ca ]; then
  cat /etc/ssl/certs/ca-certificates.crt /run/secrets/extra_ca > /tmp/ca.pem
  export SSL_CERT_FILE=/tmp/ca.pem UV_NATIVE_TLS=1
fi
exec uv sync --locked --extra serve --no-dev "$@"
SH
RUN chmod +x /usr/local/bin/uv-sync

# dependencies first, so code changes reuse this layer
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=secret,id=extra_ca,required=false uv-sync --no-install-project

COPY src ./src
COPY assets/brand ./assets/brand
COPY examples/briefs ./examples/briefs
RUN --mount=type=secret,id=extra_ca,required=false uv-sync && rm -f /tmp/ca.pem

RUN useradd --create-home --uid 10001 maguta && mkdir -p /app/data && chown maguta /app/data
USER maguta
ENV MAGUTA_ENVIRONMENT=azure \
    MAGUTA_BRIEF_DIR=/app/examples/briefs/zimbabwe-2026-11
EXPOSE 8000
CMD ["uvicorn", "--factory", "maguta.api.main:make_app", "--host", "0.0.0.0", "--port", "8000", \
     "--proxy-headers", "--forwarded-allow-ips", "*"]
