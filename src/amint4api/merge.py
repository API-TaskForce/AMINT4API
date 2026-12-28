"""S5 Fact merge: one registry of facts, with duplicates joined and contradictions kept.

Code does the merge. The only LLM call maps the free-text names of endpoints, metrics and
contexts to canonical names (one call for the whole API), because those strings cannot be
matched by rules alone. Facts with an unverified quote or a kind that does not belong to their
extractor are dropped and counted.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

from .config import PROMPTS_DIR, Settings
from .discovery import _parse_with_repair
from .extraction import EXTRACTORS, is_volume_name, plan_key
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
    facts, dropped = [], {"call_errors": 0, "unverified": 0, "wrong_kind": 0, "unsupported": 0,
                            "derived_price": 0}
    for name in EXTRACTORS:
        for f in json.loads((extract_dir / "facts" / f"{name}.json").read_text(encoding="utf-8")):
            if "error" in f:
                dropped["call_errors"] += 1
            elif not f["verified"]:
                dropped["unverified"] += 1
            elif not f["kind_ok"]:
                dropped["wrong_kind"] += 1
            elif f.get("supported") is False:                    # S4b (v2.7.0)
                dropped["unsupported"] += 1
            elif f.get("derived_price"):
                dropped["derived_price"] += 1
            else:
                if f.get("endpoint"):
                    f["endpoint"] = bare_path(f["endpoint"])
                facts.append(f)
    return facts, dropped


FORMAT_SUFFIX = re.compile(r"\.(?:json|xml|csv|html?|ya?ml|txt)$", re.I)


def bare_path(endpoint: str) -> str:
    """A query string and a response-format suffix are not part of an endpoint: the values of a
    parameter (`?mode=a`, `?mode=b`) and the formats of one path (`.json`, `.xml`) are one
    endpoint (D33, the convention of D26 for the references)."""
    e = str(endpoint).split("?", 1)[0].split("#", 1)[0].rstrip()
    return FORMAT_SUFFIX.sub("", e) or str(endpoint)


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


def mark_yearly_equivalents(registry: list[dict]) -> int:
    """A price per month with no condition that is exactly a twelfth of a yearly price stated on
    the same page is the yearly price shown per month, not the price of monthly billing. It is
    relabelled only when the same plan has another price per month (the monthly billing one)."""
    def price(f):
        return f["values"][0]["value"] if not f["conflict"] and isinstance(f["values"][0]["value"], float) else None
    prices = [f for f in registry if f["kind"] == "plan_price" and price(f) is not None and f.get("period")]
    n = 0
    for f in prices:
        if f.get("context") or str(f["period"].get("unit")).upper() != "MONTH" or f["period"].get("value") != 1:
            continue
        same = [g for g in prices if g is not f and g["plan"] == f["plan"] and g.get("currency") == f.get("currency")]
        yearly = [g for g in same if not g.get("context") and str(g["period"].get("unit")).upper() == "YEAR"
                  and abs(price(g) - 12 * price(f)) < 0.01
                  and set(g["values"][0]["pages"]) & set(f["values"][0]["pages"])]
        other_monthly = [g for g in same if str(g["period"].get("unit")).upper() == "MONTH" and price(g) != price(f)]
        if yearly and other_monthly:
            f["context"] = "billed_yearly_per_month"
            f["relabelled"] = f"a twelfth of the yearly price {yearly[0]['id']} on the same page"
            n += 1
    return n


def mark_plan_sizes(registry: list[dict]) -> int:
    """A plan sold in several sizes is not a contradiction. When the values of a quota of one plan
    (no context) all lie in a stated range of sizes, the plan's quota is its smallest size: it becomes
    `chosen`, and the sizes are listed in `plan_sizes` (decision D16). The range may be stated in the
    fact itself (iteration 1) or in another quota fact of the same metric and period, of the same
    plan or of no plan (iteration 2); the values may have been written with different words."""
    def num(x):
        return isinstance(x, (int, float)) and not isinstance(x, bool)

    def stated_ranges(f):
        return [(v["min"], v["max"]) for v in f["values"] if num(v.get("min")) and num(v.get("max"))]

    n = 0
    for f in registry:
        if f["kind"] != "quota" or not f["conflict"] or f.get("context") or not f.get("plan"):
            continue
        own = stated_ranges(f)
        ranges = list(own)
        for g in registry:
            if (g is not f and g["kind"] == "quota" and g.get("metric") == f.get("metric")
                    and g.get("period") == f.get("period") and g.get("plan") in (None, f["plan"])):
                ranges += stated_ranges(g)
        plain = [v for v in f["values"] if not (num(v.get("min")) and num(v.get("max")))]
        numbers = [v["value"] for v in plain if num(v["value"])]
        if not ranges or not numbers or len(numbers) != len(plain):
            continue                                   # a value with neither number nor range: a real conflict
        if not all(any(lo <= x <= hi for lo, hi in ranges) for x in numbers):
            continue
        sizes = sorted(set(numbers) | {float(b) for r in own for b in r})
        f["plan_sizes"] = sizes
        f["chosen"] = {"value": sizes[0], "min": None, "max": None}
        n += 1
    return n


def merge(facts: list[dict], mapping: dict, plans: list[str]) -> dict:
    display = {plan_key(p): p for p in plans}
    groups: dict[tuple, dict] = {}
    for f in facts:
        ctx = mapping["contexts"].get(f.get("context") or "", "none") if f.get("context") else "none"
        if ctx == "informational":
            continue
        pk = plan_key(f.get("plan"))
        if is_volume_name(f.get("plan"), plans):      # a size of the plans, not a plan (D16, D30)
            ctx = "volume_tier_" + re.sub(r"[^a-z0-9]+", "_", str(f["plan"]).lower()).strip("_")
            pk = None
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
    relabelled = mark_yearly_equivalents(registry)
    sized = mark_plan_sizes(registry)
    minimums = mark_plan_minimums(registry)
    return {"facts": registry,
            "stats": {"merged": len(registry), "conflicts": sum(r["conflict"] for r in registry),
                      "yearly_equivalents_relabelled": relabelled,
                      "plan_sizes": sized,
                      "plan_minimums": minimums,
                      "chosen_by_vote": sum(r["conflict"] and r["chosen"] is not None for r in registry),
                      "metric_splits": sum(r["metric_split"] for r in registry),
                      "conflicts_tied": sum(r["conflict"] and r["chosen"] is None and not r["metric_split"]
                                            for r in registry),
                      "window_conflicts": sum(r["window_conflict"] is not None for r in registry),
                      "by_kind": {k: sum(r["kind"] == k for r in registry)
                                  for k in sorted({r["kind"] for r in registry})}}}


def mark_plan_minimums(registry: list[dict]) -> int:
    """A plan whose only monthly allowance of a unit is stated as a purchasable range ("10K+", the
    context `maximum_purchasable_volume` with a `min`) has that minimum as its quota: the range
    starts at the plan's smallest size (decision D16, stability). The fact loses the context and
    its `chosen` value is the minimum; plans with a plain quota of that unit and period are left
    alone."""
    def num(x):
        return isinstance(x, (int, float)) and not isinstance(x, bool)

    plain = {(f.get("plan"), f.get("metric"), json.dumps(f.get("period"), sort_keys=True))
             for f in registry if f["kind"] == "quota" and not f.get("context") and f.get("plan")
             and any(num(v.get("value")) for v in f["values"])}
    # A plan sold only on request (custom price, no number) has no smallest size to take.
    priced = {f.get("plan") for f in registry if f["kind"] == "plan_price"
              and any(num(v.get("value")) for v in f["values"])}
    n = 0
    for f in registry:
        if f["kind"] != "quota" or not f.get("plan") or f.get("plan") not in priced:
            continue
        key = (f.get("plan"), f.get("metric"), json.dumps(f.get("period"), sort_keys=True))
        if key in plain:
            continue
        mins = {v["min"] for v in f["values"] if num(v.get("min"))}
        nums = {v["value"] for v in f["values"] if num(v.get("value"))}
        if f.get("context") == "maximum_purchasable_volume":
            # "from N" (a min) or a single stated number: the plan's smallest size
            size = min(mins) if mins else (min(nums) if len(nums) == 1 else None)
        elif not f.get("context") and not nums and len(mins) == 1:
            size = min(mins)                           # "N+" written as custom with a min
        else:
            continue
        if size is None:
            continue
        f["plan_minimum_of"] = f.get("context") or "custom_with_min"
        f["context"] = None
        f["chosen"] = {"value": float(size), "min": None, "max": None}
        f["conflict"] = False
        f["values"] = [{**f["values"][0], "value": f["chosen"]["value"], "min": None, "max": None}]
        plain.add(key)
        n += 1
    return n


def prefer_written_units(facts: list[dict], mapping: dict) -> int:
    """The canonical name of a unit is the word the quota and price facts use most often for it,
    not a synonym chosen by the canonicalizer: an API that sells one noun keeps that noun
    (decision D16, iteration 3). Only one-word names are taken, in plural."""
    counts: dict[str, dict[str, int]] = {}
    for f in facts:
        m = f.get("metric")
        canon = mapping["metrics"].get(m or "")
        if not canon or f["kind"] not in ("quota", "overage_price", "plan_price"):
            continue
        w = str(m).strip().lower()
        if re.fullmatch(r"[a-z]+(?: [a-z]+)+", w):      # "api calls": the noun is the last word (D33)
            w = w.split()[-1]
        if not re.fullmatch(r"[a-z]+", w):
            continue
        w = w if w.endswith("s") else w + "s"
        counts.setdefault(canon, {}).setdefault(w, 0)
        counts[canon][w] += 1
    taken = set(mapping["metrics"].values())
    renamed = 0
    for canon, c in counts.items():
        best = max(c.values())
        top = [w for w, n in c.items() if n == best]
        if len(top) != 1 or top[0] == canon or top[0] in taken:
            continue
        for k, v in mapping["metrics"].items():
            if v == canon:
                mapping["metrics"][k] = top[0]
        taken.add(top[0])
        renamed += 1
    return renamed


def run_merge(extract_dir: Path, settings: Settings, run: Run) -> dict:
    t0 = time.time()
    facts, dropped = load_facts(extract_dir)
    summary = json.loads((extract_dir / "facts" / "summary.json").read_text(encoding="utf-8"))
    mapping = canonicalize(facts, LLMClient(settings.llm), run)
    units_renamed = prefer_written_units(facts, mapping)
    reg = merge(facts, mapping, summary["plans"])
    reg["stats"].update(input_facts=len(facts), dropped=dropped, units_renamed=units_renamed)
    reg["plans"] = [p for p in summary["plans"] if not is_volume_name(p, summary["plans"])]
    reg["stats"]["volume_named_plans"] = [p for p in summary["plans"] if is_volume_name(p, summary["plans"])]
    run.write_json("canonical_names.json", mapping)
    run.write_json("registry.json", reg)
    run.stage("S5_merge", time.time() - t0, **{k: v for k, v in reg["stats"].items() if k != "by_kind"})
    return reg
