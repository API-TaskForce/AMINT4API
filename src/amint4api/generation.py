"""S6 Generation: the LLM writes the Datasheet from the registry; code validates it and sends the
errors back, up to `max_fixes` times (as in A-MINT). Every value carries the ids of its facts.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

import yaml

from .config import PROMPTS_DIR, Settings
from .llm import LLMClient
from .runlog import Run

TYPES = {"full_saas", "partial_saas", "api_first"}
PERIOD_UNITS = {"SECOND", "MIN", "MINUTE", "HOUR", "DAY", "WEEK", "MONTH", "YEAR"}
WINDOWS = {"rolling", "fixed_utc_midnight", "fixed_billing_cycle"}
YAML_BLOCK = re.compile(r"```(?:yaml|yml)?\s*\n(.*?)```", re.S)


def compact_facts(registry: dict) -> str:
    lines = []
    for f in registry["facts"]:
        item = {k: f[k] for k in ("id", "kind", "plan", "endpoint", "context", "metric", "period",
                                  "per", "currency", "window_type", "window_conflict", "conflict")
                if f.get(k) not in (None, False)}
        item["values"] = [{**{k: v[k] for k in ("value", "min", "max") if v.get(k) is not None},
                           "pages": len(v["pages"])} for v in f["values"]]
        if f["conflict"]:
            item["chosen"] = f.get("chosen")
            if f.get("metric_split"):
                item["metric_split"] = True
                for out, v in zip(item["values"], f["values"]):
                    out["metric_as_written"] = v.get("metric_as_written")
        item["quote"] = f["evidence"][0]["quote"][:160]
        lines.append(json.dumps(item, ensure_ascii=False))
    return "\n".join(lines)


def extract_yaml(text: str) -> str:
    m = YAML_BLOCK.findall(text)
    if m:
        return m[-1].strip()
    # No closing fence (cut answer): drop the opening fence so the parser sees only YAML.
    return re.sub(r"^.*?```(?:yaml|yml)?\s*\n", "", text, count=1, flags=re.S).strip()


def _refs(v) -> list[str]:
    return v if isinstance(v, list) else [v] if v else []


def _numbers(node, path=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _numbers(v, f"{path}.{k}" if path else str(k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _numbers(v, f"{path}[{i}]")
    elif isinstance(node, (int, float)) and not isinstance(node, bool):
        yield path, float(node)


def validate(text: str, registry: dict) -> tuple[dict | None, list[str], list[str]]:
    """(parsed datasheet, errors, warnings)."""
    try:
        ds = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        return None, [f"YAML does not parse: {exc}"], []
    if not isinstance(ds, dict):
        return None, ["the document is not a mapping"], []
    errors, warnings = [], []
    for field in ("associated_saas", "type", "url", "syntax_version", "date", "currency", "consumption_units"):
        if field not in ds:
            errors.append(f"missing header field `{field}`")
    if ds.get("type") not in TYPES:
        errors.append(f"`type` must be one of {sorted(TYPES)}")
    units = set(ds.get("consumption_units") or [])
    cap, mp, plans = ds.get("capacity") or {}, ds.get("max_power") or {}, ds.get("plans") or {}

    for block, prefix in ((cap, "quota_"), (mp, "rate_")):
        for key, q in block.items():
            if not key.startswith(prefix):
                errors.append(f"`{key}` must start with `{prefix}`")
            if re.search(r"\d", key):
                errors.append(f"`{key}` has numbers in its name")
            if not isinstance(q, dict) or "value" not in q:
                errors.append(f"`{key}` has no value")
                continue
            if q.get("unit") not in units:
                errors.append(f"`{key}` uses unit `{q.get('unit')}`, not declared in consumption_units")
            per = q.get("period")
            if not isinstance(per, dict) or str(per.get("unit", "")).upper() not in PERIOD_UNITS:
                errors.append(f"`{key}` needs period {{value, unit}} with a valid unit")
            if "window_type" in q and q["window_type"] not in WINDOWS:
                errors.append(f"`{key}` has an invalid window_type")

    def check_refs(where: str, node: dict):
        for r in _refs(node.get("quota")):
            if r not in cap:
                errors.append(f"{where}: quota `{r}` is not defined in capacity")
        for r in _refs(node.get("rate")):
            if r not in mp:
                errors.append(f"{where}: rate `{r}` is not defined in max_power")

    for pname, plan in plans.items():
        if not isinstance(plan, dict) or "price" not in plan:
            errors.append(f"plan `{pname}` has no price")
            continue
        check_refs(f"plan `{pname}`", plan)
        for path, ep in (plan.get("endpoints") or {}).items():
            if not isinstance(ep, dict):
                continue
            check_refs(f"plan `{pname}` endpoint `{path}`", ep)
            wl = ep.get("workload")
            if isinstance(wl, dict) and wl.get("unit") not in units:
                errors.append(f"plan `{pname}` endpoint `{path}`: workload unit `{wl.get('unit')}` not declared")
            for alias, sub in ep.items():
                if alias not in ("quota", "rate", "workload") and isinstance(sub, dict):
                    check_refs(f"plan `{pname}` endpoint `{path}` alias `{alias}`", sub)

    conflict_ids = {f["id"] for f in registry["facts"] if f["conflict"] or f.get("window_conflict")}
    conflicts_text = yaml.safe_dump(ds.get("conflicts") or [], allow_unicode=True)
    missing = sorted(i for i in conflict_ids if i not in conflicts_text)
    if missing:
        errors.append(f"facts with conflicting values not in `conflicts`: {', '.join(missing)}")

    known = set()
    for f in registry["facts"]:
        for v in f["values"]:
            for k in ("value", "min", "max"):
                if isinstance(v.get(k), (int, float)):
                    known.add(float(v[k]))
        for k in ("per",):
            if isinstance(f.get(k), (int, float)):
                known.add(float(f[k]))
        if f.get("period") and isinstance(f["period"].get("value"), (int, float)):
            known.add(float(f["period"]["value"]))
    core = {"capacity": cap, "max_power": mp, "plans": plans}
    untraceable = sorted({f"{p} = {n:g}" for p, n in _numbers(core) if n not in known and n not in (0.0, 1.0)})
    if untraceable:
        warnings.append("numbers not found in any fact (derived or invented): " + "; ".join(untraceable[:40]))
    return ds, errors, warnings


def generate(registry: dict, api: dict, date: str, settings: Settings, run: Run, max_fixes: int = 5) -> dict:
    template = (PROMPTS_DIR / "generation" / "datasheet.md").read_text(encoding="utf-8")
    version = hashlib.sha256(template.encode()).hexdigest()[:12]
    prompt = (template.replace("{api_name}", api["name"]).replace("{seed_url}", api.get("seed_url") or "")
              .replace("{date}", date).replace("{facts}", compact_facts(registry)))
    llm = LLMClient(settings.llm)
    t0 = time.time()
    res = llm.call(prompt, stage="S6", agent="generate", prompt_version=version)
    run.add_call(res.record)
    text = extract_yaml(res.text)
    history = []
    ds, errors, warnings = validate(text, registry)
    truncated = res.record.stop_reason == "max_tokens"
    for attempt in range(1, max_fixes + 1):
        if truncated:  # a cut answer cannot be fixed by asking again with the same limit
            errors = ["answer cut at max_tokens"] + errors
        history.append({"attempt": attempt - 1, "errors": errors, "warnings": warnings})
        if not errors or truncated:
            break
        fix = (prompt + "\n\n## YOUR PREVIOUS ANSWER\n\n```yaml\n" + text + "\n```\n\n## ERRORS TO FIX\n\n- "
               + "\n- ".join(errors) + "\n\nReturn the whole corrected YAML document, in one ```yaml code block.")
        res = llm.call(fix, stage="S6", agent=f"fix:{attempt}", prompt_version=version)
        run.add_call(res.record)
        text = extract_yaml(res.text)
        ds, errors, warnings = validate(text, registry)
        truncated = res.record.stop_reason == "max_tokens"
    else:
        if truncated:
            errors = ["answer cut at max_tokens"] + errors
        history.append({"attempt": max_fixes, "errors": errors, "warnings": warnings})
    (run.dir / "datasheet.yaml").write_text(text + "\n", encoding="utf-8")
    result = {"valid": ds is not None and not errors, "fix_attempts": len(history) - 1,
              "errors": errors, "warnings": warnings, "history": history}
    run.write_json("validation.json", result)
    run.stage("S6_generation", time.time() - t0, valid=result["valid"], fix_attempts=result["fix_attempts"])
    return result
