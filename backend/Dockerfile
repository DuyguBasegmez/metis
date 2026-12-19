FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project
COPY app ./app
COPY eval ./eval
# Run as an unprivileged user; it owns only the data dir and the eval results.
RUN useradd --system --uid 10001 --no-create-home metis \
 && mkdir -p /data /app/eval/results \
 && chown -R metis:metis /data /app/eval/results
USER metis
EXPOSE 8000
# --workers 1 is required: SSE streams, turn locks and rate limits live in process memory (SCOPE-v2.md 4.0)
CMD [".venv/bin/uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-server-header"]
