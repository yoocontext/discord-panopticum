ARG APP_BASE=runtime
FROM rust:1-slim-trixie AS rust
FROM python:3.15-trixie AS build
RUN pip install --no-cache-dir uv
COPY --from=rust /usr/local/cargo /usr/local/cargo
COPY --from=rust /usr/local/rustup /usr/local/rustup
ENV PATH="/usr/local/cargo/bin:$PATH" RUSTUP_HOME=/usr/local/rustup
WORKDIR /app
COPY pyproject.toml uv.lock ./
ARG EMBEDDINGS=false
RUN --mount=type=cache,target=/root/.cache/uv --mount=type=cache,target=/root/.cargo \
    if [ "$EMBEDDINGS" = true ]; then uv sync --frozen --extra embeddings; \
    else uv sync --frozen --no-dev; fi

FROM python:3.15-slim-trixie AS runtime
ARG EMBEDDINGS=false
RUN if [ "$EMBEDDINGS" = true ]; then \
    apt-get update && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*; fi
WORKDIR /app
COPY --from=build /app/.venv .venv
ENV PYTHONPATH=/app/src

FROM ${APP_BASE} AS app
COPY alembic.ini .
COPY migrations migrations
COPY src src
CMD [".venv/bin/python", "-m", "bootstrap.main"]
