"""S4b Semantic check of the facts (v2.7.0, D42), after the check of S4 that the quote is in the page.

S4 knows that the text of a fact exists, not that the fact says what the page says. Two checks, each
for an error that the other does not see:
  1. LLM, one call per page (and per batch of facts): the page is read again with its facts, and the
     facts that it does not support are left out (another plan, another column, a lost condition).
  2. Code: a price per unit that only restates the price of the plan (price / quota) is not a price
     that is paid. The LLM accepts it, because the page does state that number.
Nothing is deleted from facts/*.json: each fact keeps its `supported`, `check` and `derived_price`,
and S5 leaves out the rejected ones and counts them. A fact without answer is kept.
"""
from __future__ import annotations

import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .config import PROMPTS_DIR, Settings
from .discovery import _parse_with_repair
from .llm import LLMClient
from .runlog import Run

FIELDS = ("kind", "plan", "endpoint", "context", "metric", "value", "min", "max", "period", "window_type",
          "currency", "per")
BATCH = 40                 # facts per call, so that a long list does not cut the answer
MIN_PLANS = 3              # a page that restates its prices per unit does it for its whole plan ladder

SCHEMA = {
    "type": "object", "required": ["checks"],
    "properties": {"checks": {"type": "array", "items": {
        "type": "object", "required": ["id", "supported"],
        "properties": {"id": {"type": "integer"}, "supported": {"type": "boolean"},
                       "field": {"type": ["string", "null"]}, "reason": {"type": ["string", "null"]}}}}},
}


def _num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _usable(f: dict) -> bool:
    return "error" not in f and f["verified"] and f["kind_ok"]


def checkable(f: dict) -> bool:
    """Facts that would reach S5 and state something: an `operation` has no value to check."""
    return (_usable(f) and f["kind"] != "operation"
            and any(f.get(k) is not None for k in ("value", "min", "max")))


def check_batch(page_id: str, url: str, facts: list[dict], text: str, llm: LLMClient, run: Run,
                n: int = 1, max_chars: int = 80_000) -> int:
    """Writes `supported` and `check` in the facts; returns 1 if the call gave no usable answer."""
    template = (PROMPTS_DIR / "verification" / "check.md").read_text(encoding="utf-8")
    version = hashlib.sha256(template.encode()).hexdigest()[:12]
    lines = [json.dumps({"id": i, **{k: f[k] for k in FIELDS if f.get(k) is not None}, "quote": f["quote"]},
                        ensure_ascii=False) for i, f in enumerate(facts, 1)]
    prompt = (template.replace("{url}", url).replace("{facts}", "\n".join(lines))
              .replace("{content}", text[:max_chars]))
    agent = f"check:{page_id}:{n}"
    try:
        res = llm.call(prompt, stage="S4b", agent=agent, prompt_version=version)
        run.add_call(res.record)
    except Exception as exc:  # noqa: BLE001 - the facts are kept, and the failure is counted
        rec = getattr(exc, "call_record", None)
        if rec:
            run.add_call(rec)
        return 1
    parsed, _, _ = _parse_with_repair(res.text, SCHEMA, llm, run, agent, version, stage="S4b")
    if parsed is None:
        return 1
    for c in parsed["checks"]:
        if 1 <= c["id"] <= len(facts):
            f = facts[c["id"] - 1]
            f["supported"] = c["supported"]
            if not c["supported"]:
                f["check"] = {"field": c.get("field"), "reason": c.get("reason")}
    return 0


def _period(p: dict | None):
    return (p.get("value"), str(p.get("unit", "")).upper()) if p else None


def _restates(value: float, per: float, price: float, quota: float) -> bool:
    """`value` per `per` units is price / quota, rounded to the decimals that the page shows."""
    text = repr(float(value))
    decimals = 0 if text.endswith(".0") else len(text.split(".")[1]) if "e" not in text else 6
    return abs(price / quota * per - value) <= min(0.5 * 10 ** -decimals + 1e-9, 0.06 * value)


def mark_derived_prices(facts: list[dict]) -> int:
    """Marks the prices per unit that restate the price of their plan. One plan can match by chance
    (its overage costs the same as its included units), so a kind is marked only when it matches in
    every plan that has it, and in at least MIN_PLANS plans."""
    from .extraction import plan_key
    price, quota = {}, {}
    for f in facts:
        if not _usable(f) or not _num(f.get("value")) or not f["value"] or not plan_key(f.get("plan")):
            continue
        if f["kind"] == "plan_price" and f.get("period"):
            price.setdefault((plan_key(f["plan"]), (f.get("currency") or "").upper()), set()).add(
                (f["value"], _period(f["period"])))
        elif f["kind"] == "quota":
            quota.setdefault(plan_key(f["plan"]), set()).add((f["value"], _period(f.get("period"))))
    n = 0
    for kind in ("usage_price", "overage_price"):
        plans, hits = set(), {}
        for f in facts:
            if not _usable(f) or f["kind"] != kind or not _num(f.get("value")) or not f["value"]:
                continue
            k = plan_key(f.get("plan"))
            plans.add(k)
            per = f.get("per") if _num(f.get("per")) and f.get("per") else 1
            if k and any(_restates(f["value"], per, p, q)
                         for p, pp in price.get((k, (f.get("currency") or "").upper()), ())
                         for q, qp in quota.get(k, ()) if qp in (None, pp)):
                hits.setdefault(k, []).append(f)
        if len(plans) >= MIN_PLANS and set(hits) == plans:
            for fs in hits.values():
                for f in fs:
                    f["derived_price"] = True
                    n += 1
    return n


def verify(results: dict[str, list[dict]], pages: dict[str, dict], text_of, settings: Settings, run: Run,
           workers: int = 8) -> dict:
    """`results`: extractor -> facts, changed in place."""
    t0 = time.time()
    by_page: dict[str, list[dict]] = {}
    for facts in results.values():
        for f in facts:
            if checkable(f):
                by_page.setdefault(f["page_id"], []).append(f)
    llm = LLMClient(settings.llm)
    jobs = [(pid, fs[i:i + BATCH], i // BATCH + 1) for pid, fs in by_page.items() for i in range(0, len(fs), BATCH)]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        failed = sum(pool.map(lambda j: check_batch(j[0], pages[j[0]]["url"], j[1], text_of(j[0]), llm, run, j[2]),
                              jobs))
    checked = [f for fs in by_page.values() for f in fs]
    derived = mark_derived_prices([f for facts in results.values() for f in facts])
    stats = {"checked": len(checked), "calls": len(jobs), "calls_failed": failed,
             "rejected": sum(f.get("supported") is False for f in checked),
             "without_answer": sum("supported" not in f for f in checked), "derived_prices": derived}
    run.stage("S4b_check", time.time() - t0, **stats)
    return stats
