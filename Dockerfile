# The Maguta web service: question page, API and brief. Neo4j, Qdrant and the model are
# reached over the network; their addresses and keys come from the environment at run time.
# Built by infra/deploy.sh and in CI. A machine whose antivirus or proxy inspects HTTPS needs
# that switched off while it builds (the dependency downloads fail certificate checks).
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
# LightGBM needs the OpenMP runtime
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_NO_CACHE=1 \
    PYTHONUNBUFFERED=1 PATH="/app/.venv/bin:$PATH"
WORKDIR /app

# dependencies first, so code changes reuse this layer
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --extra serve --no-dev --no-install-project

COPY src ./src
COPY assets/brand ./assets/brand
COPY examples/briefs ./examples/briefs
RUN uv sync --locked --extra serve --no-dev

RUN useradd --create-home --uid 10001 maguta && mkdir -p /app/data && chown maguta /app/data
USER maguta
ENV MAGUTA_ENVIRONMENT=azure \
    MAGUTA_BRIEF_DIR=/app/examples/briefs/zimbabwe-2026-11
EXPOSE 8000
CMD ["uvicorn", "--factory", "maguta.api.main:make_app", "--host", "0.0.0.0", "--port", "8000", \
     "--proxy-headers", "--forwarded-allow-ips", "*"]
