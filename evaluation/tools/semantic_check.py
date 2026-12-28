"""Trial of a semantic check of the extracted facts (not part of the pipeline; v2.6.0 is not changed).

S4 checks in code that the quote of a fact is in its page, not that the fact says what the page says.
Here one LLM call per page receives the page and its facts and says which ones the page does not
support. The trial measures how many wrong facts it finds and how many right facts it rejects:

  known     SearchApi.io: the price per 1,000 searches of a monthly plan, extracted as `usage_price`
            (pay per use). It is wrong; the other price facts of the same pages are taken as right.
  injected  pages of the other development APIs with some facts altered on purpose (another plan or
            another value of the same page). The facts not altered are taken as right (an audit of
            204 facts on 28 Dec found about 1 % of wrong ones), so a few rejections may be correct.

Only development APIs, facts of the first 2.6.0.dev1 run. From the repository folder:

    python evaluation/tools/semantic_check.py --dry-run     (builds the cases, no API call)
    python evaluation/tools/semantic_check.py
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import random
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from amint4api.config import EVALUATION_DIR, LLMSettings
from amint4api.jsonout import extract_json
from amint4api.llm import LLMClient

VERSION = "2.6.0.dev1"
KNOWN_API = "searchapi"
FILES = ("pricing", "quotas", "rate_limits", "endpoints")
FIELDS = ("kind", "plan", "endpoint", "context", "metric", "value", "min", "max", "period", "currency", "per")
MAX_CHARS = 80_000                        # as S3 and S4

# The kinds are defined with the words of the S4 prompts. No hint about the known error.
PROMPT = """# Fact Checker

You receive one page of the official website or documentation of an API and a list of facts that
another reader extracted from it. For each fact, decide whether the page supports it as a whole.

## KINDS OF FACT

- `plan_price`: the price of a plan for a billing period ("custom" when it is negotiated).
- `overage_price`: the price of usage above what a plan includes.
- `usage_price`: the price paid for each use when usage is paid per use, not above an included
  allowance (pay as you go).
- `addon_price`: the price of something bought in addition to a plan.
- `quota`: the total amount of a metric that can be consumed in a period.
- `consumption_rule`: a rule about what counts towards a quota or what does not.
- `rate`: the maximum number of units allowed per unit of time.
- `burst`: a short-term allowance above the sustained rate.
- `concurrency`: the maximum number of requests in progress at the same time.
- `request_consumption`: how many units of a metric one request consumes.
- `request_limit`: the maximum a single request can carry or process.

## HOW TO CHECK

- Find the quote in the page and read what surrounds it: headings, the header of its table, the
  column and the row, the name of the plan or operation it belongs to.
- A fact is `supported` only if its kind, plan, endpoint, context, value, unit and period are what
  the page says there. An empty field means that the fact does not state it: that is not an error.
- A different wording of the same thing is not an error.
- Use only this page, not your own knowledge.

## PAGE

URL: {url}

{content}

## FACTS

{facts}

## OUTPUT FORMAT

Return ONLY one JSON object, with one check per fact, in the same order:

```json
{"checks": [{"id": <id of the fact>, "supported": <true or false>, "field": "<the wrong field, or null>", "reason": "<at most 15 words>"}]}
```
"""


def first_run(api: str):
    return sorted((EVALUATION_DIR / "runs" / VERSION / api).glob("*-run"))[0]


def load(api: str):
    """page id -> verified facts with a value, and the folder of the pages."""
    run = first_run(api)
    snap = json.loads((run / "run.json").read_text(encoding="utf-8"))["snapshot"].replace("\\", "/")
    pages = defaultdict(list)
    for name in FILES:
        for f in json.loads((run / "facts" / f"{name}.json").read_text(encoding="utf-8")):
            if "error" in f or not f["verified"] or not f["kind_ok"] or f["kind"] == "operation":
                continue
            if all(f.get(k) is None for k in ("value", "min", "max")):
                continue
            pages[f["page_id"]].append(f)
    return pages, EVALUATION_DIR / snap


def key(f: dict) -> tuple:
    return tuple(json.dumps(f.get(k), sort_keys=True) for k in FIELDS if k != "context")


def alter(f: dict, page: list[dict], rng: random.Random) -> tuple[dict, str] | None:
    """The fact with the plan or the value of another fact of the same kind and page."""
    known = {key(x) for x in page}
    options = []
    for other in page:
        if other is f or other["kind"] != f["kind"]:
            continue
        for field in ("plan", "value"):
            if other.get(field) is None or f.get(field) is None or other[field] == f[field]:
                continue
            new = copy.deepcopy(f)
            new[field] = other[field]
            if key(new) not in known:
                options.append((new, field))
    # Another plan is the harder error (the quote often holds the value but not the plan): preferred.
    plans = [o for o in options if o[1] == "plan"]
    if plans and rng.random() < 0.8:
        return rng.choice(plans)
    return rng.choice(options) if options else None


def build(rng: random.Random, known_pages: int, pages_per_api: int) -> list[dict]:
    cases = []
    pages, snap = load(KNOWN_API)
    with_error = sorted(p for p, fs in pages.items() if any(f["kind"] == "usage_price" for f in fs))
    for pid in rng.sample(with_error, known_pages):
        items = [{"fact": f, "wrong": f["kind"] == "usage_price", "type": "known"} for f in pages[pid]]
        cases.append({"api": KNOWN_API, "group": "known", "page": pid, "snap": snap, "items": items})
    apis = sorted(d.name for d in (EVALUATION_DIR / "runs" / VERSION).iterdir() if d.is_dir() and d.name != KNOWN_API)
    for api in apis:
        pages, snap = load(api)
        fit = sorted(p for p, fs in pages.items() if 4 <= len(fs) <= 40)
        for pid in rng.sample(fit, min(pages_per_api, len(fit))):
            items = [{"fact": f, "wrong": False, "type": None} for f in pages[pid]]
            for i in rng.sample(range(len(items)), max(1, len(items) // 3)):
                changed = alter(pages[pid][i], pages[pid], rng)
                if changed:
                    items[i] = {"fact": changed[0], "wrong": True, "type": changed[1]}
            cases.append({"api": api, "group": "injected", "page": pid, "snap": snap, "items": items})
    return cases


def check(case: dict, llm: LLMClient, version: str) -> dict:
    text = (case["snap"] / f"{case['page']}.md").read_text(encoding="utf-8")[:MAX_CHARS]
    lines = []
    for i, it in enumerate(case["items"], 1):
        f = it["fact"]
        lines.append(json.dumps({"id": i, **{k: f[k] for k in FIELDS if f.get(k) is not None}, "quote": f["quote"]},
                                ensure_ascii=False))
    prompt = (PROMPT.replace("{url}", case["items"][0]["fact"]["url"]).replace("{facts}", "\n".join(lines))
              .replace("{content}", text))
    out = {"api": case["api"], "group": case["group"], "page": case["page"], "cost_usd": 0.0, "error": None}
    answers = {}
    try:
        res = llm.call(prompt, stage="semantic_check", agent=f"{case['api']}:{case['page']}", prompt_version=version)
        out["cost_usd"] = res.record.cost_usd
        answers = {int(c["id"]): c for c in extract_json(res.text)["checks"]}
    except Exception as exc:  # noqa: BLE001 - a failed page is reported, not hidden
        out["error"] = f"{type(exc).__name__}: {exc}"
    out["facts"] = [{"wrong": it["wrong"], "type": it["type"], "answer": answers.get(i),
                     **{k: it["fact"].get(k) for k in FIELDS}, "quote": it["fact"]["quote"]}
                    for i, it in enumerate(case["items"], 1)]
    return out


def report(results: list[dict]) -> dict:
    count = Counter()
    for r in results:
        for f in r["facts"]:
            a = f["answer"]
            verdict = "no answer" if a is None else "rejected" if a.get("supported") is False else "accepted"
            count[(r["group"], f["type"] if f["wrong"] else "right", verdict)] += 1

    def line(label: str, group: str, types: tuple) -> dict:
        n = {v: sum(count[(group, t, v)] for t in types) for v in ("rejected", "accepted", "no answer")}
        total = n["rejected"] + n["accepted"]
        share = 100 * n["rejected"] / total if total else 0.0
        extra = f"  ({n['no answer']} without answer)" if n["no answer"] else ""
        print(f"  {label:<46} {n['rejected']:>4} of {total:<4} {share:5.1f} %{extra}")
        return {**n, "rejected_pct": round(share, 1)}

    out = {}
    print("\nWRONG facts rejected (higher is better)")
    out["known_wrong"] = line("SearchApi.io, price read as pay per use", "known", ("known",))
    out["injected_plan"] = line("other APIs, another plan", "injected", ("plan",))
    out["injected_value"] = line("other APIs, another value", "injected", ("value",))
    print("\nRIGHT facts rejected (lower is better)")
    out["known_right"] = line("SearchApi.io", "known", ("right",))
    out["injected_right"] = line("other APIs", "injected", ("right",))
    failed = [f"{r['api']}:{r['page']}" for r in results if r["error"]]
    out["failed_pages"] = failed
    out["cost_usd"] = round(sum(r["cost_usd"] for r in results), 4)
    print(f"\nPages: {len(results)}, failed: {len(failed)} {failed if failed else ''}\nCost: {out['cost_usd']:.4f} USD")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--known-pages", type=int, default=8)
    ap.add_argument("--pages-per-api", type=int, default=2)
    ap.add_argument("--seed", type=int, default=20261228)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    cases = build(random.Random(a.seed), a.known_pages, a.pages_per_api)
    kinds = Counter((c["group"], it["type"] if it["wrong"] else "right") for c in cases for it in c["items"])
    print(f"{len(cases)} pages (one call each), facts:", {f"{g}/{t}": n for (g, t), n in sorted(kinds.items())})
    if a.dry_run:
        return
    settings = LLMSettings()
    llm = LLMClient(settings)
    version = hashlib.sha256(PROMPT.encode()).hexdigest()[:12]
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda c: check(c, llm, version), cases))
    summary = report(results)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = EVALUATION_DIR / "semantic_check" / f"{stamp}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"facts_from": VERSION, "model": settings.model, "effort": settings.effort,
                                "prompt_version": version, "prompt": PROMPT, "args": vars(a), "summary": summary,
                                "pages": results}, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"Saved in {path}")


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()                         # ANTHROPIC_API_KEY from .env, as the CLI does
    main()
