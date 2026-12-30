# A-MINT4API - context for Claude Code

Research code for a JCIS 2027 paper. A-MINT4API generates Datasheets (ACM2YAML 0.3) of APIs from
their public documentation (pricing pages, help centres, developer docs). Methodology matters as much
as code: every result must be reproducible from a clean commit and every decision written down.

## Read first
- `../contexto/ESTADO.md`: state of the paper and of the experiment, the change of plan of
  14 Dec 2026 (more domains, domain-agnostic pipeline) and how Daniel works.
- `docs/architecture.md`: stages S1-S6 and decisions D1-D20 (D12-D15 = ground-truth protocol).
- `docs/evaluation.md`: everything that was run, with results, deviations and limitations.
- `evaluation/references/README.md`: inclusion criterion of reference sources (tiers A/B,
  essential, exclusions, rendered-page rule).
- `evaluation/references/<api>/`: worked examples of the full ground-truth procedure
  (`ahasend` is the most complete: exploration, sources, datasheet, review, adjudication).

## Rules
- Model `claude-haiku-5-5`. Every LLM call goes through `amint4api.llm.LLMClient` (tokens,
  searches, cost, 100K price tier logged).
- **Domain-agnostic.** Prompts and code must not assume a domain (email or any other): no domain
  words, units or examples. Prompts never use examples from real APIs or providers; the vocabulary
  comes from the ACM (metric, quota, rate, concurrency, CRF, scope). If something does not fit the
  ACM, the model is extended, not the prompt.
- APIs with `split: evaluation` in `evaluation/apis.yaml` are never used to tune anything. An API
  whose output has been seen cannot be an evaluation API of a later version.
- A change to `src/` (code, `src/amint4api/prompts/` or `src/amint4api/schemas/`) is a new version (SemVer; `.devN` while tuning). Never compare
  runs across a prompt change without saying so. Frozen versions are git tags (`v2.3.0`).
- Runs go to `evaluation/runs/<version>/<api>/<run-id>/` and are committed; scores to
  `evaluation/scores/<version>/<api>/` (`evaluation/tools/score_all.py <api> <version>`).
- References (`evaluation/references/<api>/`) follow decision D13 once a run exists: only factual
  errors are corrected, with a dated note and an adjudication file.
- Ground truth for a new API: use the `ground-truth` skill (`.claude/skills/ground-truth/`).
- Conventional Commits. Commands given to Daniel are complete, copy-paste ready for Windows
  PowerShell (no placeholders). Python 3.11+. Tests: `pytest`.

## Commands (Windows, from this folder)
    .venv\Scripts\python.exe -m pip install -e .[dev]
    .venv\Scripts\python.exe -m pytest
    .venv\Scripts\python.exe -m amint4api.cli discover <api> --crawl
    .venv\Scripts\python.exe -m amint4api.cli pool <api> --name <YYYY-MM-DD>
    .venv\Scripts\python.exe evaluation/tools/retry_failed.py <api> <YYYY-MM-DD>
    .venv\Scripts\python.exe -m amint4api.cli run <api> --pool <YYYY-MM-DD> --discovery-from <S1a>,<S1b>,<S1c>
    .venv\Scripts\python.exe evaluation/tools/score_all.py <api> <version>
