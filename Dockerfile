FROM ghcr.io/astral-sh/uv:latest AS uv
FROM rust:1-slim-trixie AS rust
FROM python:3.15-trixie AS build
COPY --from=uv /uv /usr/local/bin/uv
COPY --from=rust /usr/local/cargo /usr/local/cargo
COPY --from=rust /usr/local/rustup /usr/local/rustup
ENV PATH="/usr/local/cargo/bin:$PATH" RUSTUP_HOME=/usr/local/rustup
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv --mount=type=cache,target=/root/.cargo uv sync --frozen --no-dev

FROM python:3.15-slim-trixie
WORKDIR /app
COPY --from=build /app/.venv .venv
ENV PYTHONPATH=/app/src
COPY alembic.ini .
COPY migrations migrations
COPY src src
CMD [".venv/bin/python", "-m", "bootstrap.main"]
