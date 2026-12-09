"""S3 Routing: classify every snapshot page by its content, so each extractor reads only its pages.

One LLM call per page. A page goes to the extractors of the blocks it contains; pages with no
block are dropped. Each block must come with a literal quote, checked against the page text.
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
from .runlog import Run

BLOCKS = ["pricing", "quotas", "rate_limits", "endpoints"]


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def quote_in_page(quote: str, page: str) -> bool:
    """True if the quote appears in the page, ignoring whitespace, case and Markdown table bars."""
    q = _squash(quote.replace("|", " ").replace("*", ""))
    p = _squash(page.replace("|", " ").replace("*", ""))
    return bool(q) and q in p


def classify_page(page: dict, text: str, template: str, version: str, schema: dict,
                  llm: LLMClient, run: Run, max_chars: int) -> dict:
    truncated = len(text) > max_chars
    prompt = template.replace("{url}", page["url"]).replace("{content}", text[:max_chars])
    out = {"id": page["id"], "url": page["url"], "approx_tokens": page.get("approx_tokens", 0),
           "truncated": truncated, "blocks": [], "evidence": [], "errors": []}
    try:
        res = llm.call(prompt, stage="S3", agent=f"route:{page['id']}", prompt_version=version)
        run.add_call(res.record)
    except Exception as exc:
        rec = getattr(exc, "call_record", None)
        if rec:
            run.add_call(rec)
        out["errors"].append(f"call failed: {exc}")
        out["blocks"] = list(BLOCKS)          # keep the page if it could not be classified
        out["kept_because"] = "classification failed"
        return out
    parsed, errs, _ = _parse_with_repair(res.text, schema, llm, run, f"route:{page['id']}", version, stage="S3")
    out["errors"].extend(errs)
    if parsed is None:
        out["blocks"] = list(BLOCKS)
        out["kept_because"] = "invalid answer"
        return out
    out["blocks"] = [b for b in BLOCKS if b in parsed["blocks"]]
    out["confidence"] = parsed["confidence"]
    out["evidence"] = [dict(e, verified=quote_in_page(e["quote"], text)) for e in parsed["evidence"]]
    return out


def route(snapshot_dir: Path, settings: Settings, run: Run, workers: int = 8,
          max_chars: int = 80_000, only: set[str] | None = None) -> dict:
    """`only`: page ids to read (the pages this run discovered); None reads the whole snapshot."""
    index = json.loads((snapshot_dir / "index.json").read_text(encoding="utf-8"))
    pages = [p for p in index["pages"] if "error" not in p and (only is None or p["id"] in only)]
    template = (PROMPTS_DIR / "routing" / "classify.md").read_text(encoding="utf-8")
    version = hashlib.sha256(template.encode()).hexdigest()[:12]
    schema = json.loads((SCHEMAS_DIR / "routing_output.schema.json").read_text())
    llm = LLMClient(settings.llm)
    t0 = time.time()

    def work(p: dict) -> dict:
        text = (snapshot_dir / f"{p['id']}.md").read_text(encoding="utf-8")
        return classify_page(p, text, template, version, schema, llm, run, max_chars)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(work, pages))

    kept = [r for r in results if r["blocks"]]
    routing = {
        "snapshot": str(snapshot_dir),
        "prompt_version": version,
        "extractors": {b: [r["id"] for r in kept if b in r["blocks"]] for b in BLOCKS},
        "pages": results,
        "stats": {
            "pages": len(results),
            "kept": len(kept),
            "kept_tokens": sum(r["approx_tokens"] for r in kept),
            "all_tokens": sum(r["approx_tokens"] for r in results),
            "tokens_per_extractor": {b: sum(r["approx_tokens"] for r in kept if b in r["blocks"])
                                     for b in BLOCKS},
            "unverified_quotes": sum(not e["verified"] for r in results for e in r["evidence"]),
            "pages_with_errors": sum(bool(r["errors"]) for r in results),
        },
    }
    run.write_json("routing.json", routing)
    run.stage("S3_routing", time.time() - t0, **{k: v for k, v in routing["stats"].items()
                                                  if k != "tokens_per_extractor"})
    return routing
