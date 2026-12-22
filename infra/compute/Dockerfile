# Built from the repository root; .dockerignore there allows only what this copies.
FROM --platform=linux/amd64 ghcr.io/astral-sh/uv:0.10.9 AS uv

FROM --platform=linux/amd64 python:3.12-slim
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project --no-cache
COPY src ./src
RUN uv sync --locked --no-dev --no-editable --no-cache
CMD ["sleep", "infinity"]
