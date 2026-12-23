FROM ghcr.io/astral-sh/uv:0.14.0-python3.12-trixie-slim
WORKDIR /srv/backend
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-default-groups
COPY app ./app
ENV PATH="/srv/backend/.venv/bin:$PATH" WEALTHLENS_DATA_DIR=/srv/data
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
