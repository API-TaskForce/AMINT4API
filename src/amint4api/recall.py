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


def _tiers(ref: dict) -> dict[str, set]:
    """A: tier-A pages; E: essential tier-A pages; B: tier-B pages."""
    src = ref["sources"]
    return {
        "A": {_key(s["url"]) for s in src if s["tier"] == "A"},
        "E": {_key(s["url"]) for s in src if s["tier"] == "A" and s.get("essential", True)},
        "B": {_key(s["url"]) for s in src if s["tier"] == "B"},
    }


def _key(url: str) -> str:
    u = normalize_url(url)
    return u[:-5] if u.endswith(".html") else u


def recall(run_dir: Path) -> dict:
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    sm = json.loads((run_dir / "sourcemap.json").read_text(encoding="utf-8"))
    ref = yaml.safe_load((EVALUATION_DIR / "references" / run["api"] / "sources.yaml")
                         .read_text(encoding="utf-8"))
    tiers = _tiers(ref)
    got = {_key(s["url"]) for s in sm["sources"]}
    by_agent: dict[str, set] = {}
    for s in sm["sources"]:
        for a in s["found_by"]:
            by_agent.setdefault(a, set()).add(_key(s["url"]))
    return {
        "run": run["run_id"],
        "found": len(got),
        "recall_essential": f"{len(tiers['E'] & got)}/{len(tiers['E'])}",
        "recall_A": f"{len(tiers['A'] & got)}/{len(tiers['A'])}",
        "recall_B": f"{len(tiers['B'] & got)}/{len(tiers['B'])}",
        "precision": round(len((tiers["A"] | tiers["B"]) & got) / len(got), 2) if got else 0.0,
        "A_by_agent": {a: len(tiers["A"] & u) for a, u in sorted(by_agent.items())},
        "missing_A": sorted(tiers["E"] - got),
    }


def routing_recall(routing: dict, api_slug: str) -> dict:
    """Which reference pages S3 kept, and how much of what it kept is in the reference."""
    ref_file = EVALUATION_DIR / "references" / api_slug / "sources.yaml"
    if not ref_file.exists():
        return {}
    ref = yaml.safe_load(ref_file.read_text(encoding="utf-8"))
    tiers = _tiers(ref)
    kept = {_key(p["url"]) for p in routing["pages"] if p["blocks"]}
    seen = {_key(p["url"]) for p in routing["pages"]}
    return {
        "kept_essential": f"{len(tiers['E'] & kept)}/{len(tiers['E'] & seen)}",
        "kept_A": f"{len(tiers['A'] & kept)}/{len(tiers['A'] & seen)}",
        "kept_B": f"{len(tiers['B'] & kept)}/{len(tiers['B'] & seen)}",
        "precision_kept": round(len((tiers["A"] | tiers["B"]) & kept) / len(kept), 2) if kept else 0.0,
        "dropped_A": sorted((tiers["E"] & seen) - kept),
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
        print(f"{res['run']}: found {res['found']}  recall essential {res['recall_essential']}  recall A {res['recall_A']}  recall B {res['recall_B']}  "
              f"precision {res['precision']}  A by agent {res['A_by_agent']}")
        for u in res["missing_A"]:
            print(f"    missing essential: {u}")


if __name__ == "__main__":
    main()
