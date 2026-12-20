# discord-panopticum

A local Discord search and analytics service in development. See the
[MVP plan](docs/project/mvp.md) and [architecture](docs/project/architecture.md).

## Local startup

Use Python 3.15, uv, just and Docker Compose on macOS or Linux. Run from
the repository root. Keep an existing `.dev.env` if you have one.

```bash
cp -n .dev.env.example .dev.env
uv sync --locked
just pg
just alembic-upgrade-head
uv run pytest -q
just app
```

Only PostgreSQL starts in Docker. The example uses loopback port 55432.
The process logs the pgvector version and waits for Ctrl+C or SIGTERM.
Discord is disabled by default. See [Discord settings](docs/discord.md#доступ-к-истории)
before enabling the client. Configured voice channels contribute aggregate
counts to [server reports](docs/discord.md#отчёт-по-серверу). Named rankings
use synthetic fixtures only. Sync and voice tests create and drop temporary
databases on the same PostgreSQL instance and need CREATEDB privileges.
The local Compose role has these privileges. Run `just pg-down` to
stop PostgreSQL and keep its volume.

For a containerized process use `just app-docker` in place of `just app`.
It also starts PostgreSQL and runs migrations from the host. Stop the
application with `just app-down` before stopping PostgreSQL.

## Windows and NVIDIA (Docker Desktop)

Use Linux containers with GPU support. Copy `.dev.env.example` to
`.dev.env` on first use and set `MODEL_DIR` to the absolute Windows folder
containing the local [EmbeddingGemma 2](https://huggingface.co/google/embeddinggemma-2)
snapshot (forward slashes, e.g. `C:/models/embeddinggemma-2`). The CUDA
override mounts it read-only and selects CUDA explicitly. Keep the weights
outside the build context. From PowerShell in the repository root run

```powershell
.\scripts\cuda.ps1 up
.\scripts\cuda.ps1 test
.\scripts\cuda.ps1 bench
```

`up` builds the development image with PyTorch and FFmpeg on first use,
starts PostgreSQL, runs migrations and starts the app. Repeat after changing
`.dev.env`. Use `.\scripts\cuda.ps1 up -Build` after code or dependency changes.
`test` runs the integration suite and `bench` exercises the real model on
synthetic text, pictures and video in a temporary database. Use
`.\scripts\cuda.ps1 down` to stop the stack and retain the database volume.

The Windows script keeps Python, PyTorch, CUDA libraries and FFmpeg in a
local `discord-panopticum:cuda-runtime-*` image keyed by the contents of
`Dockerfile`, `pyproject.toml` and `uv.lock`. With that image present,
`.\scripts\cuda.ps1 up -Build` only rebuilds the application after edits to
source or migrations. Use `.\scripts\cuda.ps1 build` to build without
restarting. Changed dependency inputs or a missing runtime image trigger
a runtime build. Run `.\scripts\cuda.ps1 up -RefreshRuntime` to check for
updated upstream base images even when the local runtime exists.

Discord and indexing stay off until configured. Keep `DS__BOT_TOKEN` in
`.dev.env`. Set the reader, retention and channel scope following the
[Discord guide](docs/discord.md#доступ-к-истории) before enabling the bot.
Set `EMBEDDING__SOURCES` and `EMBEDDING__ENABLED=true` to index allowed channels.

On Apple Silicon run the model on the host with `just pg`,
`just alembic-upgrade-head` and
`PYTHONPATH=src uv run --locked --extra embeddings python -m bootstrap.main`.
Install FFmpeg with ffprobe for video. The native `EMBEDDING__DEVICE=auto`
preference order is CUDA, MPS, CPU. Explicit `cuda` or `mps` requires the
requested accelerator. The model loads on first use.

Architecture rules for coding agents live in `AGENTS.md`. The root file contains
project-wide rules, while files inside specific directories add instructions for
the layer or module an agent is currently working with.

The optional [read-only MCP endpoint](docs/mcp.md) runs on loopback in the
same process. It is disabled by default and has a separate export scope.
See [Selection](docs/intelligence.md#selection) for snapshot limits.

## Synchronizing agent instructions

`scripts/sync_agents.py` reads the `[[tool.discord_panopticum.agents]]` configuration
from `pyproject.toml`, renders templates from `agents/`, and keeps the generated
`AGENTS.md` files in sync. It only generates module guides for configured
directories that already exist, unless the rule sets `create = true`.

```bash
uv run scripts/sync_agents.py --write  # create or update generated guides
uv run scripts/sync_agents.py          # check that guides are up to date
```

## Adding a module

`scripts/create_module.py` creates `src/modules/{module_name}` with every
configured layer directory and its `AGENTS.md` guide:

```bash
uv run scripts/create_module.py billing
uv run scripts/sync_agents.py --write
```

Commit the generated `AGENTS.md` files with the module.

The check is also part of pre-commit, preventing outdated generated guides from
being committed.

## Local semantic search

The [optional model](docs/intelligence.md#локальный-поиск-4b) is disabled by
default. Run the [offline benchmark](docs/rnd/multimodal/README.md) on synthetic
data with local EmbeddingGemma 2 weights, FFmpeg and PostgreSQL.

```sh
PYTHONPATH=src:tests uv run --locked --extra embeddings python docs/rnd/multimodal/measure.py
```

## Development

```bash
uv run pre-commit install
uv run pre-commit run --all-files
uv run pytest  # requires the migrated PostgreSQL instance above
```
