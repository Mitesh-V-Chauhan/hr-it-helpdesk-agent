FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock helpdesk.yaml ./
RUN uv sync --frozen --no-dev --no-cache --no-install-project
COPY helpdesk helpdesk
COPY policies policies
COPY db db
RUN useradd --create-home app && mkdir -p .data/models && chown -R app .data
USER app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
