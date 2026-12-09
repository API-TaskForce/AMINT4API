# A-MINT4API

A-MINT4API is an LLM-based pipeline that extracts Datasheets for Product APIs.
A Datasheet describes the plans, quotas, rate limits and endpoint consumption
of an API in ACM2YAML.

## Versions

| Version | Folder | Description |
|---------|--------|-------------|
| v1 | `v1-skills/` | Ten Claude Skills run by hand. Used in the TFM. |
| v2 | `src/` (in progress) | Programmatic pipeline through the Claude API. See `docs/architecture.md`. |

## v2 quick start

```
python -m venv .venv
.venv\Scripts\activate          (Windows)   |   source .venv/bin/activate   (Linux, macOS)
pip install -e .[dev]
copy .env.example .env          (then write your ANTHROPIC_API_KEY in .env)
pytest
python -m amint4api.cli discover mailersend
```

Each run writes its outputs and `run.json` (settings, tokens, searches, cost, time)
to `evaluation/runs/<version>/<api>/<run-id>/`.

See `CHANGELOG.md` for the history of each version.
