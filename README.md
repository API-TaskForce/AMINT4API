# A-MINT4API

A-MINT4API is an LLM-based pipeline that extracts Datasheets for Product APIs.
A Datasheet describes the plans, quotas, rate limits and endpoint consumption
of an API in ACM2YAML.

## Versions

| Version | Folder | Description |
|---------|--------|-------------|
| v1 | `v1-skills/` | Ten Claude Skills run by hand. Used in the TFM. |
| v2 | `src/` | Programmatic pipeline through the Claude API (frozen as v2.0.0 for the evaluation). See `docs/architecture.md` and `docs/evaluation.md`. |

## v2 quick start

```
python -m venv .venv
.venv\Scripts\activate          (Windows)   |   source .venv/bin/activate   (Linux, macOS)
pip install -e .[dev]
copy .env.example .env          (then write your ANTHROPIC_API_KEY in .env)
pytest
python -m amint4api.cli run mailersend --pool 2026-12-09
```

`run` executes S1–S6 in one run folder and scores the Datasheet when the API has a reference.
With `--pool DATE` it uses the pooled snapshot of that date and reads only the pages its own
discovery found (decision D15). Each stage can also be run alone (`discover`, `snapshot`,
`route`, `extract`, `merge`, `generate`, `score`).

Each run writes its outputs and `run.json` (settings, tokens, searches, cost, time)
to `evaluation/runs/<version>/<api>/<run-id>/`.

See `CHANGELOG.md` for the history of each version.
