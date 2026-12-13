# cornelius-runner

Headless runner for Cornelius. OpenRouter chat completions, a non-interactive tool loop, a Sectio publishing guard, and `cornelius sync`, which mirrors pages into `$CORNELIUS_STATE_DIR/mirror`. The system prompt is `PROMPT.md`. Tests talk to a mock MCP server and a fake OpenRouter transport.

## Run from this directory

```bash
uv sync --group dev
uv run cornelius doctor
uv run cornelius sync
uv run cornelius run recall --help
uv run pytest
```

`cornelius doctor` prints each required variable as `present` or `missing` and never prints the value. `cornelius run` options go before the skill name:

```bash
uv run cornelius run --budget-usd 0.5 recall the question
```

Required environment variables: `OPENROUTER_API_KEY`, `SECTIO_MCP_URL`, `SECTIO_API_KEY`, `SECTIO_SPACE_ID`. `cornelius sync` also needs `CORNELIUS_STATE_DIR`. `doctor` does not print that one.

Model roles live in `config/models.yaml`. Override one role with `CORNELIUS_MODEL_<ROLE>` and `CORNELIUS_MODEL_<ROLE>_FALLBACK`.
