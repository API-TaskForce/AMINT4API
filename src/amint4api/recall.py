"""Recall of S1 against the reference source list of the API.

    python -m amint4api.recall mailersend              (every run of that API)
    python -m amint4api.recall <run_dir> [<run_dir> ...]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml

from .config import EVALUATION_DIR
from .urls import normalize_url


def _key(url: str) -> str:
    u = normalize_url(url)
    return u[:-5] if u.endswith(".html") else u


def recall(run_dir: Path) -> dict:
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    sm = json.loads((run_dir / "sourcemap.json").read_text(encoding="utf-8"))
    ref = yaml.safe_load((EVALUATION_DIR / "references" / run["api"] / "sources.yaml")
                         .read_text(encoding="utf-8"))
    tiers = {t: {_key(s["url"]) for s in ref["sources"] if s["tier"] == t} for t in ("A", "B")}
    got = {_key(s["url"]) for s in sm["sources"]}
    by_agent: dict[str, set] = {}
    for s in sm["sources"]:
        for a in s["found_by"]:
            by_agent.setdefault(a, set()).add(_key(s["url"]))
    return {
        "run": run["run_id"],
        "found": len(got),
        "recall_A": f"{len(tiers['A'] & got)}/{len(tiers['A'])}",
        "recall_B": f"{len(tiers['B'] & got)}/{len(tiers['B'])}",
        "precision": round(len((tiers["A"] | tiers["B"]) & got) / len(got), 2) if got else 0.0,
        "A_by_agent": {a: len(tiers["A"] & u) for a, u in sorted(by_agent.items())},
        "missing_A": sorted(tiers["A"] - got),
    }


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="amint4api.recall")
    p.add_argument("runs", nargs="+", help="an API slug, or run folders")
    args = p.parse_args(argv).runs
    runs: list[Path] = []
    for a in args:
        if Path(a).is_dir():
            runs.append(Path(a))
        else:   # an API slug: every run of that API, oldest first
            runs.extend(sorted(d for d in (EVALUATION_DIR / "runs").glob(f"*/{a}/*")
                               if (d / "sourcemap.json").exists()))
    if not runs:
        raise SystemExit(f"No runs found for {args}")
    for r in runs:
        res = recall(r)
        print(f"{res['run']}: found {res['found']}  recall A {res['recall_A']}  recall B {res['recall_B']}  "
              f"precision {res['precision']}  A by agent {res['A_by_agent']}")
        for u in res["missing_A"]:
            print(f"    missing A: {u}")


if __name__ == "__main__":
    main()
