"""Compare the discovery output (S1) of two runs.

    python -m amint4api.compare <run_dir_a> <run_dir_b>
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def load(run_dir: Path) -> tuple[dict, dict]:
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    sm = json.loads((run_dir / "sourcemap.json").read_text(encoding="utf-8"))
    return run, sm


def compare(a_dir: Path, b_dir: Path) -> dict:
    run_a, sm_a = load(a_dir)
    run_b, sm_b = load(b_dir)
    urls_a = {s["url"]: s for s in sm_a["sources"]}
    urls_b = {s["url"]: s for s in sm_b["sources"]}
    both = sorted(urls_a.keys() & urls_b.keys())
    only_a = sorted(urls_a.keys() - urls_b.keys())
    only_b = sorted(urls_b.keys() - urls_a.keys())
    union = len(urls_a.keys() | urls_b.keys())

    def summary(run: dict, sm: dict) -> dict:
        t = run["totals"]
        return {
            "run_id": run["run_id"],
            "git_commit": (run.get("git_commit") or "")[:7],
            "git_dirty": run.get("git_dirty"),
            "search_tool": run["settings"]["discovery"]["web_search_tool"],
            "sources": sm["stats"]["total"],
            "by_agent": sm["stats"]["by_agent"],
            "not_seen_in_search": sm["stats"]["not_seen_in_search"],
            "searches": t["web_search_requests"],
            "input_tokens": t["input_tokens"],
            "output_tokens": t["output_tokens"],
            "long_tier_requests": t["long_tier_requests"],
            "cost_usd": t["cost_usd"],
            "seconds": t["seconds"],
        }

    return {
        "a": summary(run_a, sm_a),
        "b": summary(run_b, sm_b),
        "both": both,
        "only_a": [(u, urls_a[u]["categories"], urls_a[u]["confidence"]) for u in only_a],
        "only_b": [(u, urls_b[u]["categories"], urls_b[u]["confidence"]) for u in only_b],
        "jaccard": round(len(both) / union, 3) if union else 1.0,
    }


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="amint4api.compare")
    p.add_argument("run_a", type=Path)
    p.add_argument("run_b", type=Path)
    args = p.parse_args(argv)
    c = compare(args.run_a, args.run_b)
    keys = [k for k in c["a"] if k != "by_agent"]
    print(f"{'':22}{'A':>28}{'B':>28}")
    for k in keys:
        print(f"{k:22}{str(c['a'][k]):>28}{str(c['b'][k]):>28}")
    print(f"{'by_agent':22}{str(c['a']['by_agent']):>28}  {str(c['b']['by_agent'])}")
    print(f"\nURLs in both: {len(c['both'])}   only A: {len(c['only_a'])}   only B: {len(c['only_b'])}"
          f"   Jaccard: {c['jaccard']}")
    for title, rows in (("Only in A", c["only_a"]), ("Only in B", c["only_b"])):
        if rows:
            print(f"\n{title}:")
            for url, cats, conf in rows:
                print(f"  {conf:4.2f}  {url}  {cats}")


if __name__ == "__main__":
    main()
