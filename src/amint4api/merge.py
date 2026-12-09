"""S5 Fact merge: one registry of facts, with duplicates joined and contradictions kept.

Code does the merge. The only LLM call maps the free-text names of endpoints, metrics and
contexts to canonical names (one call for the whole API), because those strings cannot be
matched by rules alone. Facts with an unverified quote or a kind that does not belong to their
extractor are dropped and counted.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

from .config import PROMPTS_DIR, Settings
from .discovery import _parse_with_repair
from .extraction import EXTRACTORS, plan_key
from .llm import LLMClient
from .runlog import Run

PERIOD_UNITS = {"SEC": "SECOND", "SECONDS": "SECOND", "MIN": "MINUTE", "MINUTES": "MINUTE",
                "HOURS": "HOUR", "DAYS": "DAY", "WEEKS": "WEEK", "MONTHS": "MONTH", "YEARS": "YEAR"}

CANON_SCHEMA = {
    "type": "object", "required": ["endpoints", "metrics", "contexts"],
    "properties": {k: {"type": "object", "additionalProperties": {"type": "string"}}
                   for k in ("endpoints", "metrics", "contexts")},
}


def load_facts(extract_dir: Path) -> tuple[list[dict], dict]:
    facts, dropped = [], {"call_errors": 0, "unverified": 0, "wrong_kind": 0}
    for name in EXTRACTORS:
        for f in json.loads((extract_dir / "facts" / f"{name}.json").read_text(encoding="utf-8")):
            if "error" in f:
                dropped["call_errors"] += 1
            elif not f["verified"]:
                dropped["unverified"] += 1
            elif not f["kind_ok"]:
                dropped["wrong_kind"] += 1
            else:
                facts.append(f)
    return facts, dropped


def canonicalize(facts: list[dict], llm: LLMClient, run: Run) -> dict:
    lists = {k: sorted({str(f.get(k[:-1])) for f in facts if f.get(k[:-1])})
             for k in ("endpoints", "metrics", "contexts")}
    template = (PROMPTS_DIR / "merge" / "canonicalize.md").read_text(encoding="utf-8")
    version = hashlib.sha256(template.encode()).hexdigest()[:12]
    prompt = template
    for k, values in lists.items():
        prompt = prompt.replace("{" + k + "}", "\n".join(f"- {v}" for v in values) or "(none)")
    res = llm.call(prompt, stage="S5", agent="canonicalize", prompt_version=version)
    run.add_call(res.record)
    parsed, errs, _ = _parse_with_repair(res.text, CANON_SCHEMA, llm, run, "canonicalize", version, stage="S5")
    mapping = parsed or {"endpoints": {}, "metrics": {}, "contexts": {}}
    # Any string the model left out maps to itself (lower case), so nothing is lost.
    for k, values in lists.items():
        for v in values:
            mapping[k].setdefault(v, v.lower())
    mapping["_errors"] = errs
    return mapping


def _period(p: dict | None) -> tuple | None:
    if not p:
        return None
    unit = str(p.get("unit", "")).upper()
    return (p.get("value"), PERIOD_UNITS.get(unit, unit))


def _value(v):
    if isinstance(v, str):
        try:
            return float(v.replace(",", ""))
        except ValueError:
            return v.strip().lower()
    return float(v) if isinstance(v, (int, float)) else v


def vote(values: list[dict]) -> dict | None:
    """The value stated by more distinct pages; None on a tie (decision D10)."""
    ranked = sorted(values, key=lambda v: len(v["pages"]), reverse=True)
    if len(ranked) > 1 and len(ranked[0]["pages"]) == len(ranked[1]["pages"]):
        return None
    return {k: ranked[0][k] for k in ("value", "min", "max")}


def merge(facts: list[dict], mapping: dict, plans: list[str]) -> dict:
    display = {plan_key(p): p for p in plans}
    groups: dict[tuple, dict] = {}
    for f in facts:
        ctx = mapping["contexts"].get(f.get("context") or "", "none") if f.get("context") else "none"
        if ctx == "informational":
            continue
        pk = plan_key(f.get("plan"))
        key = (
            f["kind"],
            pk,
            mapping["endpoints"].get(f.get("endpoint") or "", None) if f.get("endpoint") else None,
            ctx,
            mapping["metrics"].get(f.get("metric") or "", None) if f.get("metric") else None,
            _period(f.get("period")),
            f.get("per"),
            (f.get("currency") or "").upper() or None,
        )
        g = groups.setdefault(key, {"values": {}, "windows": {}, "written": {}, "evidence": []})
        # The window is not part of the value: a page that does not state it does not contradict
        # a page that does.
        val = (_value(f.get("value")), f.get("min"), f.get("max"))
        g["values"].setdefault(val, []).append(f["page_id"])
        g["written"].setdefault(val, set()).add(str(f.get("metric") or "").strip().lower())
        if f.get("window_type"):
            g["windows"].setdefault(f["window_type"], []).append(f["page_id"])
        g["evidence"].append({"page_id": f["page_id"], "url": f["url"], "quote": f["quote"],
                              "extractor": f["extractor"]})

    registry = []
    for i, (key, g) in enumerate(sorted(groups.items(), key=lambda kv: [str(x) for x in kv[0]]), 1):
        kind, pk, endpoint, ctx, metric, period, per, currency = key
        values = [{"value": v[0], "min": v[1], "max": v[2], "pages": sorted(set(p)),
                   "metric_as_written": sorted(g["written"][v])}
                  for v, p in g["values"].items()]
        # Values that never share an original metric string may be two different measures that
        # canonical names joined (a container and its units), not a contradiction: no vote.
        written = [set(v["metric_as_written"]) for v in values]
        metric_split = len(values) > 1 and all(not (a & b) for i, a in enumerate(written)
                                                for b in written[i + 1:])
        windows = {w: sorted(set(p)) for w, p in g["windows"].items()}
        registry.append({
            "id": f"F{i:03d}",
            "kind": kind,
            "plan": display.get(pk, pk),
            "endpoint": endpoint,
            "context": None if ctx == "none" else ctx,
            "metric": metric,
            "period": {"value": period[0], "unit": period[1]} if period else None,
            "per": per,
            "currency": currency,
            "values": values,
            "conflict": len(values) > 1,
            "metric_split": metric_split,
            "chosen": None if metric_split else vote(values),
            "window_type": next(iter(windows)) if len(windows) == 1 else None,
            "window_conflict": windows if len(windows) > 1 else None,
            "evidence": g["evidence"],
        })
    return {"facts": registry,
            "stats": {"merged": len(registry), "conflicts": sum(r["conflict"] for r in registry),
                      "chosen_by_vote": sum(r["conflict"] and r["chosen"] is not None for r in registry),
                      "metric_splits": sum(r["metric_split"] for r in registry),
                      "conflicts_tied": sum(r["conflict"] and r["chosen"] is None and not r["metric_split"]
                                            for r in registry),
                      "window_conflicts": sum(r["window_conflict"] is not None for r in registry),
                      "by_kind": {k: sum(r["kind"] == k for r in registry)
                                  for k in sorted({r["kind"] for r in registry})}}}


def run_merge(extract_dir: Path, settings: Settings, run: Run) -> dict:
    t0 = time.time()
    facts, dropped = load_facts(extract_dir)
    summary = json.loads((extract_dir / "facts" / "summary.json").read_text(encoding="utf-8"))
    mapping = canonicalize(facts, LLMClient(settings.llm), run)
    reg = merge(facts, mapping, summary["plans"])
    reg["stats"].update(input_facts=len(facts), dropped=dropped)
    reg["plans"] = summary["plans"]
    run.write_json("canonical_names.json", mapping)
    run.write_json("registry.json", reg)
    run.stage("S5_merge", time.time() - t0, **{k: v for k, v in reg["stats"].items() if k != "by_kind"})
    return reg
