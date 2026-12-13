# cornelius-runner

Headless runner for Cornelius. OpenRouter chat completions, a non-interactive tool loop, a Sectio publishing guard, and `cornelius sync`, which mirrors pages into `$CORNELIUS_STATE_DIR/mirror`. The system prompt is `PROMPT.md` at the repo root. Tests talk to a mock MCP server and a fake OpenRouter transport.

`uv sync` in this directory installs one command, `cornelius`, from `[project.scripts]`.

## Install

From a clean checkout, in this directory:

```bash
uv sync
uv run cornelius doctor
uv run cornelius sync
uv run cornelius run <skill>
```

`uv sync --group dev` also installs pytest. `cornelius run` options go before the skill name:

```bash
uv run cornelius run --budget-usd 0.5 recall the question
```

Skill text is `prompts/skills/<name>.md` at the repo root when that file exists. Otherwise the runner reads `.claude/skills/<name>/SKILL.md`. `PROMPT.md` is prepended either way.

## cornelius doctor

Prints each variable as `present` or `missing`. Never prints the value. Exits 0 when all four are set, and 1 when any is missing. Does not call OpenRouter or Sectio.

Checks:

- `OPENROUTER_API_KEY`
- `SECTIO_MCP_URL`
- `SECTIO_API_KEY`
- `SECTIO_SPACE_ID`

Does not read `CORNELIUS_STATE_DIR`.

## cornelius sync

Refreshes `$CORNELIUS_STATE_DIR/mirror` from Sectio and prints one JSON report. Does not call a model.

Requires:

- `SECTIO_MCP_URL`
- `SECTIO_API_KEY`
- `SECTIO_SPACE_ID`
- `CORNELIUS_STATE_DIR`

## cornelius run

Runs one skill and prints one JSON receipt on stdout. Diagnostics go to stderr.

Requires:

- `OPENROUTER_API_KEY`
- `SECTIO_MCP_URL`
- `SECTIO_API_KEY`
- `SECTIO_SPACE_ID`

`insight-capture-format` also requires `CORNELIUS_STATE_DIR`, because the runner syncs the mirror after publish. When `CORNELIUS_STATE_DIR` is set, other runs write the usage log under it. When it is unset, the log goes under the system temp directory.

Optional:

- `OPENROUTER_BASE_URL` (default `https://openrouter.ai/api/v1`)
- `OPENROUTER_HTTP_REFERER`
- `OPENROUTER_X_TITLE` (default `cornelius`)
- `CORNELIUS_WORKSPACE` (default: the repo root)
- `CORNELIUS_REPO` (points `repo_root()` at another tree; tests use this)
- `CORNELIUS_MODEL_<ROLE>` and `CORNELIUS_MODEL_<ROLE>_FALLBACK` override one role in `config/models.yaml`

