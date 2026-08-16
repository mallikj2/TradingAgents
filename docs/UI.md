# TradingAgents local web UI

The Streamlit console runs the existing `TradingAgentsGraph` directly. It does
not replace or copy the analysis engine.

## Start on Windows

From PowerShell in the repository folder:

```powershell
New-Item -ItemType Directory -Path .\reports -Force
docker compose up --build tradingagents-ui
```

Open <http://localhost:8501>.

The UI reads provider credentials from the existing `.env` file. Never enter an
API key into the browser or commit `.env` to GitHub.

Reports persist on Windows under `TradingAgents\reports`, while checkpoints,
cache, and decision memory remain in the `tradingagents_data` Docker volume.

## First baseline

Use `AAPL`, all four analysts, one research debate round, one risk round, and a
completed market date. Repeat the same run three times before changing models.

## Ollama

Start the local model service first:

```powershell
docker compose --profile ollama up -d ollama
docker compose exec ollama ollama pull qwen3:latest
docker compose up --build tradingagents-ui
```

Choose `Ollama` in the UI. Its Docker-network endpoint defaults to
`http://ollama:11434/v1`.

## Stop

```powershell
docker compose down
```

The reports folder and named volumes are preserved.

