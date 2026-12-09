FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /uvx /bin/

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Dependencies first, so code changes don't invalidate this layer
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev

# Bake the embedding model into the image (ADR 0002): no download at runtime, works offline.
# Must match EMBEDDING_MODEL in app/config.py.
ARG EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
ENV EMBEDDING_CACHE_DIR=/app/models
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('${EMBEDDING_MODEL}', cache_dir='/app/models')"
# Same for the local speech model, the fallback for voice transcription (ADR 0011), ~145 MB.
# Must match WHISPER_MODEL in app/config.py.
ARG WHISPER_MODEL=base
ENV WHISPER_CACHE_DIR=/app/models/whisper
RUN python -c "from faster_whisper import download_model; download_model('${WHISPER_MODEL}', cache_dir='/app/models/whisper')"
ENV HF_HUB_OFFLINE=1

COPY alembic.ini ./
COPY app ./app

RUN useradd --create-home appuser && chown -R appuser /app
USER appuser

# Hosts such as Render set PORT; locally it is 8000.
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://localhost:' + os.environ.get('PORT', '8000') + '/health')"

# Migrate, then serve. Fine for one instance; with several, run migrations as a separate release step.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port ${PORT:-8000}"]
