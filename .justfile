set dotenv-load := true

compose := "docker compose --env-file .dev.env"

stack := compose + " -f docker_compose/pg.yaml -f docker_compose/app.yaml"

app:
    PYTHONPATH=src uv run python -m bootstrap.main

app-docker: pg alembic-upgrade-head
    {{stack}} up -d --build discord-panopticum

app-down:
    {{stack}} rm -sf discord-panopticum

pg:
    {{compose}} -f docker_compose/pg.yaml up -d --wait discord-panopticum-pg

pg-down:
    {{compose}} -f docker_compose/pg.yaml down

minio:
    {{compose}} -f docker_compose/minio.yaml up -d

minio-down:
    {{compose}} -f docker_compose/minio.yaml down

redis:
    {{compose}} -f docker_compose/redis.yaml up -d

redis-down:
    {{compose}} -f docker_compose/redis.yaml down

alembic-upgrade-head:
    uv run alembic upgrade head
