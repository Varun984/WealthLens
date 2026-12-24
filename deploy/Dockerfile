# The backend with its data inside, for a host without mounted folders.
# Build from the repo root: docker build -f deploy/Dockerfile .
FROM ghcr.io/astral-sh/uv:0.14.0-python3.12-trixie-slim
WORKDIR /srv/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-default-groups
COPY backend/app ./app
COPY backend/scripts/__init__.py backend/scripts/precompute.py ./scripts/
COPY data/cache /srv/data/cache
COPY data/demo /srv/data/demo
COPY data/eval /srv/data/eval
COPY data/review /srv/data/review
COPY data/watch /srv/data/watch
ENV PATH="/srv/backend/.venv/bin:$PATH" WEALTHLENS_DATA_DIR=/srv/data WEALTHLENS_RESULTS_DIR=/srv/results
# Free hosts have little processor time, so the backtests run here instead of on the first visit.
RUN python -m scripts.precompute
ENV WEALTHLENS_UPLOADS_ENABLED=false
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
