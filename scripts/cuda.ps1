param(
    [ValidateSet('up', 'test', 'bench', 'down')]
    [string]$Action = 'up',
    [switch]$Build
)

$ErrorActionPreference = 'Stop'

function Invoke-PanopticumCompose {
    & docker compose --env-file .dev.env -f docker_compose/pg.yaml `
        -f docker_compose/app.yaml -f docker_compose/cuda.yaml @args
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Compose failed (exit $LASTEXITCODE)"
    }
}

Push-Location (Join-Path $PSScriptRoot '..')
try {
    if ($Action -eq 'down') {
        Invoke-PanopticumCompose down
        return
    }

    if ($Build -or !(docker image ls --quiet discord-panopticum:cuda)) {
        Invoke-PanopticumCompose build discord-panopticum
    }
    Invoke-PanopticumCompose up -d --wait discord-panopticum-pg
    if ($Action -eq 'up') {
        Invoke-PanopticumCompose run --rm --no-deps discord-panopticum `
            .venv/bin/python -m alembic upgrade head
        Invoke-PanopticumCompose up -d --wait discord-panopticum
        return
    }

    $options = @(
        'run', '--rm', '--no-deps',
        '-e', 'DISCORD__ENABLED=false', '-e', 'MCP__ENABLED=false',
        '-e', 'DS__BOT_TOKEN=', '-e', 'DISCORD__TOKEN=',
        '-e', 'PYTHONPATH=/app/src:/app/tests',
        '-v', "${PWD}/tests:/app/tests:ro",
        '-v', "${PWD}/docs/rnd/multimodal:/app/bench:ro",
        'discord-panopticum', '.venv/bin/python'
    )
    if ($Action -eq 'bench') {
        Invoke-PanopticumCompose @options bench/measure.py
    } else {
        Invoke-PanopticumCompose @options -m pytest -q
    }
} finally {
    Pop-Location
}
