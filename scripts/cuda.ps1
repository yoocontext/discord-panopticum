param(
    [ValidateSet('up', 'test', 'bench', 'down', 'build')]
    [string]$Action = 'up',
    [switch]$Build,
    [switch]$RefreshRuntime
)

$ErrorActionPreference = 'Stop'

function Invoke-PanopticumCompose {
    & docker compose --env-file .dev.env -f docker_compose/pg.yaml `
        -f docker_compose/app.yaml -f docker_compose/cuda.yaml @args
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Compose failed (exit $LASTEXITCODE)"
    }
}

function Build-PanopticumCuda {
    $hashes = Get-FileHash -Algorithm SHA256 -Path Dockerfile, pyproject.toml, uv.lock
    $key = ($hashes | ForEach-Object { $_.Hash.Substring(0, 20) }) -join '-'
    $runtime = "discord-panopticum:cuda-runtime-$key".ToLowerInvariant()

    if ($RefreshRuntime -or !(docker image ls --quiet $runtime)) {
        $options = @()
        if ($RefreshRuntime) {
            $options += '--pull'
        }
        & docker build @options --target runtime --build-arg EMBEDDINGS=true -t $runtime .
        if ($LASTEXITCODE -ne 0) {
            throw "CUDA runtime build failed (exit $LASTEXITCODE)"
        }
    }

    Invoke-PanopticumCompose build --build-arg "APP_BASE=$runtime" discord-panopticum
}

Push-Location (Join-Path $PSScriptRoot '..')
try {
    if ($Action -eq 'down') {
        Invoke-PanopticumCompose down
        return
    }

    if ($Action -eq 'build' -or $Build -or $RefreshRuntime -or !(docker image ls --quiet discord-panopticum:cuda)) {
        Build-PanopticumCuda
    }
    if ($Action -eq 'build') {
        return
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
