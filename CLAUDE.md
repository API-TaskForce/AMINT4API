# A-MINT4API — context for Claude Code

Research code for a JCIS 2027 paper. A-MINT4API extracts Datasheets (ACM2YAML 0.3)
for Product APIs from their public documentation. Methodology matters as much as code.

## Read first
- `docs/architecture.md`: stages S1–S7, what each reads and writes, open decisions D1–D5.
- `v1-skills/`: version 1 (Claude Skills, TFM). The v2 prompts are derived from them.
- The improved A-MINT (`tesis/experimentacion/A-MINT`) is the reference for conventions:
  native Anthropic client, `output_config.effort`, no temperature, cost per call.

## Rules
- Model `claude-haiku-5-5`. Every LLM call goes through `amint4api.llm.LLMClient`
  so that tokens, searches, cost and the 100K price tier are logged.
- APIs with `split: evaluation` in `evaluation/apis.yaml` are not run while the pipeline
  is being tuned. Tune only on MailerSend.
- Prompts live in `prompts/`. A change to a prompt changes its hash in run.json; never
  edit a prompt and compare runs without saying so.
- Runs go to `evaluation/runs/<version>/<api>/<run-id>/` and are committed.
- Conventional Commits; SemVer tags. Python 3.11+. Tests: `pytest`.

## Commands
    pip install -e .[dev]
    pytest
    python -m amint4api.cli discover mailersend
