"""S4 Extraction: four extractors read the routed pages one by one and return facts with quotes.

E1 (pricing) runs first; the plan names it finds are passed to E2, E3 and E4 as a vocabulary.
Each call reads one page, so no call gets near the long-prompt price tier. Code checks every
fact: schema, kind allowed for the extractor, quote present in the page, plan in vocabulary.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .config import PROMPTS_DIR, SCHEMAS_DIR, Settings
from .discovery import _parse_with_repair
from .llm import LLMClient
from .routing import quote_in_page
from .runlog import Run

EXTRACTORS = {
    "pricing": ["plan_price", "overage_price", "addon_price"],
    "quotas": ["quota", "consumption_rule"],
    "rate_limits": ["rate", "burst", "concurrency"],
    "endpoints": ["request_consumption", "request_limit"],
}


def plan_key(name: str | None) -> str | None:
    if not name:
        return None
    k = re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()
    k = re.sub(r"\bplan\b", "", k).strip()
    return k or None


def build_vocabulary(facts: list[dict]) -> list[str]:
    """Plan names found by E1, deduplicated by their key, in order of appearance."""
    seen: dict[str, str] = {}
    for f in facts:
        k = plan_key(f.get("plan"))
        if k and k not in seen:
            seen[k] = f["plan"]
    return list(seen.values())


def _template(extractor: str) -> tuple[str, str]:
    body = (PROMPTS_DIR / "extraction" / f"{extractor}.md").read_text(encoding="utf-8")
    common = (PROMPTS_DIR / "extraction" / "_common.md").read_text(encoding="utf-8")
    template = body + "\n\n" + common
    return template, hashlib.sha256(template.encode()).hexdigest()[:12]


def extract_page(extractor: str, page: dict, text: str, vocabulary: list[str], schema: dict,
                 llm: LLMClient, run: Run, max_chars: int = 80_000) -> list[dict]:
    template, version = _template(extractor)
    plans = "\n".join(f"- {p}" for p in vocabulary) if vocabulary else "(none known yet)"
    prompt = (template.replace("{kinds}", ", ".join(EXTRACTORS[extractor]))
              .replace("{plans}", plans).replace("{url}", page["url"])
              .replace("{content}", text[:max_chars]))
    agent = f"{extractor}:{page['id']}"
    base = {"extractor": extractor, "page_id": page["id"], "url": page["url"], "prompt_version": version}
    try:
        res = llm.call(prompt, stage="S4", agent=agent, prompt_version=version)
        run.add_call(res.record)
    except Exception as exc:
        rec = getattr(exc, "call_record", None)
        if rec:
            run.add_call(rec)
        return [dict(base, error=f"call failed: {exc}")]
    parsed, errs, _ = _parse_with_repair(res.text, schema, llm, run, agent, version, stage="S4")
    if parsed is None:
        return [dict(base, error="; ".join(errs))]
    vocab_keys = {plan_key(v) for v in vocabulary}
    out = []
    for f in parsed["facts"]:
        fact = dict(base, **f)
        fact["kind_ok"] = f["kind"] in EXTRACTORS[extractor]
        fact["verified"] = quote_in_page(f["quote"], text)
        fact["plan_known"] = (f.get("plan") is None or not vocabulary
                              or plan_key(f.get("plan")) in vocab_keys)
        out.append(fact)
    return out


def extract(routing: dict, snapshot_dir: Path, settings: Settings, run: Run, workers: int = 8) -> dict:
    schema = json.loads((SCHEMAS_DIR / "facts_output.schema.json").read_text())
    llm = LLMClient(settings.llm)
    pages = {p["id"]: p for p in routing["pages"]}
    texts: dict[str, str] = {}

    def text_of(pid: str) -> str:
        if pid not in texts:
            texts[pid] = (snapshot_dir / f"{pid}.md").read_text(encoding="utf-8")
        return texts[pid]

    def run_extractor(name: str, vocabulary: list[str]) -> list[dict]:
        ids = routing["extractors"].get(name, [])
        with ThreadPoolExecutor(max_workers=workers) as pool:
            chunks = pool.map(lambda pid: extract_page(name, pages[pid], text_of(pid), vocabulary,
                                                       schema, llm, run), ids)
        return [f for chunk in chunks for f in chunk]

    t0 = time.time()
    results = {"pricing": run_extractor("pricing", [])}
    good_pricing = [f for f in results["pricing"] if "error" not in f and f["verified"] and f["kind_ok"]]
    vocabulary = build_vocabulary(good_pricing)
    run.stage("S4_E1_pricing", time.time() - t0, facts=len(results["pricing"]), plans=vocabulary)

    t1 = time.time()
    with ThreadPoolExecutor(max_workers=3) as pool:
        others = dict(zip(["quotas", "rate_limits", "endpoints"],
                          pool.map(lambda n: run_extractor(n, vocabulary), ["quotas", "rate_limits", "endpoints"])))
    results.update(others)
    run.stage("S4_E2_E4", time.time() - t1)

    for name, facts in results.items():
        run.write_json(f"facts/{name}.json", facts)
    stats = {
        name: {
            "pages": len(routing["extractors"].get(name, [])),
            "facts": sum("error" not in f for f in facts),
            "unverified": sum("error" not in f and not f["verified"] for f in facts),
            "wrong_kind": sum("error" not in f and not f["kind_ok"] for f in facts),
            "unknown_plan": sum("error" not in f and not f["plan_known"] for f in facts),
            "page_errors": sum("error" in f for f in facts),
        }
        for name, facts in results.items()
    }
    summary = {"plans": vocabulary, "stats": stats}
    run.write_json("facts/summary.json", summary)
    return summary
