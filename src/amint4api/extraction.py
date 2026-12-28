"""S4 Extraction: four extractors read the routed pages one by one and return facts with quotes.

E1 (pricing) runs first; the plan names it finds are passed to E2, E3 and E4 as a vocabulary.
Each call reads one page, so no call gets near the long-prompt price tier. Code checks every
fact: schema, kind allowed for the extractor, quote present in the page, plan in vocabulary.
Then the semantic check (verification.py, v2.7.0) says which facts their page does not support.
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
from .verification import verify

EXTRACTORS = {
    "pricing": ["plan_price", "overage_price", "usage_price", "addon_price"],
    "quotas": ["quota", "consumption_rule"],
    "rate_limits": ["rate", "burst", "concurrency"],
    "endpoints": ["operation", "request_consumption", "request_limit"],
}


NUMBER_WORDS = {"one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "twenty",
                "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety", "hundred",
                "thousand", "million", "billion", "k", "m"}


CODE_NAME = re.compile(r"[a-z]+[-_]?\d+[km]?")


def is_volume_name(name, plans=None) -> bool:
    """A name made only of a volume ("10k", "5 million plan"), a volume followed by one word
    ("50,000 units plan") or another plan's name followed by a volume ("Basic 10k" when "Basic" is
    a plan) names a size of the plans, not a plan (decision D16). A code name, letters joined to a
    number with at most a hyphen ("AB-200", "x100"), is a plan (2.4.0.dev1); so is a word that is
    not a plan followed by a volume ("AB 10", "Name 500k"): the page names that plan so (D30).
    `plans` are the plan names of the same API (the name itself is ignored)."""
    bare = re.sub(r"\s+plan$", "", str(name or "").strip().lower())
    if CODE_NAME.fullmatch(bare):
        return False
    toks = [x for x in re.split(r"[^a-z0-9]+", str(name or "").lower()) if x and x != "plan"]
    isnum = [x in NUMBER_WORDS or bool(re.fullmatch(r"\d+[km]?", x)) for x in toks]
    words = [x for x, n in zip(toks, isnum) if not n]
    if not any(isnum) or len(words) > 1:
        return False
    if not words or isnum[0]:                  # only a volume, or a volume first
        return True
    own = plan_key(name)
    others = {plan_key(p) for p in (plans or []) if plan_key(p) and plan_key(p) != own}
    return words[0] in others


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

    check = verify(results, pages, text_of, settings, run, workers)     # S4b (v2.7.0)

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
    summary = {"plans": vocabulary, "stats": stats, "check": check}
    run.write_json("facts/summary.json", summary)
    return summary
