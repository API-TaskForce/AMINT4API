# A-MINT4API

A-MINT4API is an LLM-based pipeline that extracts Datasheets for Product APIs.
A Datasheet describes the plans, quotas, rate limits and endpoint consumption
of an API in ACM2YAML.

## Versions

| Version | Folder | Description |
|---------|--------|-------------|
| v1 | `v1-skills/` | Ten Claude Skills run by hand. Used in the TFM. |
| v2 | `src/` | Programmatic pipeline through the Claude API (frozen as v2.0.0 for the evaluation). See `docs/architecture.md` and `docs/evaluation.md`. |

## Use it with any API

From 2.6.1 on, the pipeline is a package that works without this repository. It behaves as v2.6.0, the
version of the paper.

```
pip install https://github.com/API-TaskForce/AMINT4API/releases/download/v2.6.1/amint4api-2.6.1-py3-none-any.whl
python -m playwright install chromium
amint4api datasheet --name "Example API" --url https://example.com/pricing --workdir out --max-cost 1
```

Install the wheel of the release and not the repository, which also holds hundreds of MB of the
experiment. It needs `ANTHROPIC_API_KEY` in the environment, and each extraction costs money. From Python:

```python
from amint4api import extract_datasheet

result = extract_datasheet("Example API", "https://example.com/pricing", "out", max_cost_usd=1)
print(result.datasheet, result.valid, result.incomplete, result.cost_usd)
```

A generated Datasheet is a draft: `result.facts` has the page and the quote behind each value, so that a
person can review it.

## The experiment: v2 quick start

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
