"""Command line.

    python -m amint4api.cli discover mailersend
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml
from dotenv import load_dotenv

from .config import EVALUATION_DIR, SEARCH_TOOLS, Settings
from .discovery import discover
from .runlog import Run
from .extraction import extract
from .recall import routing_recall
from .routing import route
from .snapshot import snapshot


def load_api(slug: str) -> dict:
    apis = yaml.safe_load((EVALUATION_DIR / "apis.yaml").read_text(encoding="utf-8"))["apis"]
    for api in apis:
        if api["slug"] == slug:
            return api
    sys.exit(f"Unknown API '{slug}'. Known: {', '.join(a['slug'] for a in apis)}")


def latest_run(slug: str) -> Path:
    runs = sorted(d for d in (EVALUATION_DIR / "runs").glob(f"*/{slug}/*") if (d / "sourcemap.json").exists())
    if not runs:
        sys.exit(f"No discovery run with a sourcemap for '{slug}'. Run: python -m amint4api.cli discover {slug}")
    return runs[-1]


def run_snapshot(slug: str) -> None:
    load_api(slug)
    run_dir = latest_run(slug)
    sm = json.loads((run_dir / "sourcemap.json").read_text(encoding="utf-8"))
    out_dir, index = snapshot(sm, slug)
    (out_dir / "source_run.txt").write_text(str(run_dir.relative_to(EVALUATION_DIR)), encoding="utf-8")
    st = index["stats"]
    print(f"Snapshot: {out_dir}")
    print(f"From run: {run_dir.name}")
    print(f"Pages: {st['sources']}  ok: {st['ok']}  failed: {st['failed']}  "
          f"possibly empty (need a browser): {st['needs_render']}  "
          f"text: ~{st['approx_tokens']:,} tokens  time: {st['seconds']}s")


def latest_snapshot(slug: str) -> Path:
    snaps = sorted(d for d in (EVALUATION_DIR / "snapshots" / slug).glob("*") if (d / "index.json").exists())
    if not snaps:
        sys.exit(f"No snapshot for '{slug}'. Run: python -m amint4api.cli snapshot {slug}")
    return snaps[-1]


def run_route(slug: str, effort: str | None) -> None:
    api = load_api(slug)
    settings = Settings()
    if effort:
        settings.llm.effort = effort
    snap = latest_snapshot(slug)
    run = Run(slug, settings, label="route")
    run.meta["snapshot"] = str(snap.relative_to(EVALUATION_DIR))
    try:
        routing = route(snap, settings, run)
    finally:
        path = run.close()
    totals = json.loads(path.read_text(encoding="utf-8"))["totals"]
    st = routing["stats"]
    print(f"Run: {run.dir}")
    print(f"Snapshot: {snap.name}  pages: {st['pages']}  kept: {st['kept']}  "
          f"tokens kept: ~{st['kept_tokens']:,} of ~{st['all_tokens']:,}")
    print(f"Tokens per extractor: {st['tokens_per_extractor']}")
    print(f"Unverified quotes: {st['unverified_quotes']}  pages with errors: {st['pages_with_errors']}")
    rr = routing_recall(routing, api["slug"])
    if rr:
        print(f"Reference pages kept: essential {rr['kept_essential']}  A {rr['kept_A']}  B {rr['kept_B']}  "
              f"precision of kept: {rr['precision_kept']}")
        for u in rr["dropped_A"]:
            print(f"    dropped essential: {u}")
    print(f"Cost: ${totals['cost_usd']:.4f}  long-tier requests: {totals['long_tier_requests']}  "
          f"time: {totals['seconds']}s")


def latest_routing(slug: str) -> Path:
    runs = sorted(d for d in (EVALUATION_DIR / "runs").glob(f"*/{slug}/*") if (d / "routing.json").exists())
    if not runs:
        sys.exit(f"No routing run for '{slug}'. Run: python -m amint4api.cli route {slug}")
    return runs[-1]


def run_extract(slug: str, effort: str | None) -> None:
    load_api(slug)
    settings = Settings()
    if effort:
        settings.llm.effort = effort
    route_dir = latest_routing(slug)
    routing = json.loads((route_dir / "routing.json").read_text(encoding="utf-8"))
    snap = Path(routing["snapshot"])
    if not snap.is_absolute():
        snap = EVALUATION_DIR.parent / snap
    if not (snap / "index.json").exists():      # routing.json written on another machine
        snap = EVALUATION_DIR / "snapshots" / slug / Path(routing["snapshot"]).name
    run = Run(slug, settings, label="extract")
    run.meta["routing_run"] = str(route_dir.relative_to(EVALUATION_DIR))
    run.meta["snapshot"] = str(snap.relative_to(EVALUATION_DIR))
    try:
        summary = extract(routing, snap, settings, run)
    finally:
        path = run.close()
    totals = json.loads(path.read_text(encoding="utf-8"))["totals"]
    print(f"Run: {run.dir}")
    print(f"From routing run: {route_dir.name}")
    print(f"Plans found by E1: {summary['plans']}")
    for name, st in summary["stats"].items():
        print(f"  {name:12} pages {st['pages']:3}  facts {st['facts']:4}  unverified {st['unverified']:3}  "
              f"wrong kind {st['wrong_kind']:2}  unknown plan {st['unknown_plan']:3}  page errors {st['page_errors']}")
    print(f"Calls: {totals['calls']}  tokens in/out: {totals['input_tokens']:,}/{totals['output_tokens']:,}  "
          f"long-tier requests: {totals['long_tier_requests']}  cost: ${totals['cost_usd']:.4f}  "
          f"time: {totals['seconds']}s")


def main(argv: list[str] | None = None) -> None:
    load_dotenv()
    p = argparse.ArgumentParser(prog="amint4api")
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("discover", help="S1: find the official sources of one API")
    d.add_argument("api", help="slug in evaluation/apis.yaml")
    d.add_argument("--effort", choices=["low", "medium", "high"], help="override the effort setting")
    d.add_argument("--max-searches", type=int, help="override max searches per agent")
    d.add_argument("--search-tool", choices=SEARCH_TOOLS,
                   help="web search tool version (web_search_20260209 = dynamic filtering)")
    d.add_argument("--crawl", action="store_true",
                   help="also collect URLs from the seed page and the sitemaps, classified by the LLM")
    d.add_argument("--label", help="short tag added to the run folder name, e.g. dynfilter")
    s = sub.add_parser("snapshot", help="S2: download and clean the sources of the latest discovery run")
    s.add_argument("api", help="slug in evaluation/apis.yaml")
    r = sub.add_parser("route", help="S3: classify the pages of the latest snapshot by content")
    r.add_argument("api", help="slug in evaluation/apis.yaml")
    r.add_argument("--effort", choices=["low", "medium", "high"], help="override the effort setting")
    e = sub.add_parser("extract", help="S4: extract facts from the pages of the latest routing run")
    e.add_argument("api", help="slug in evaluation/apis.yaml")
    e.add_argument("--effort", choices=["low", "medium", "high"], help="override the effort setting")
    args = p.parse_args(argv)
    if args.cmd == "extract":
        return run_extract(args.api, args.effort)
    if args.cmd == "snapshot":
        return run_snapshot(args.api)
    if args.cmd == "route":
        return run_route(args.api, args.effort)

    settings = Settings()
    if args.effort:
        settings.llm.effort = args.effort
    if args.max_searches:
        settings.discovery.max_searches_per_call = args.max_searches
    if args.crawl:
        settings.discovery.crawl = True
    if args.search_tool:
        settings.discovery.web_search_tool = args.search_tool

    api = load_api(args.api)
    if api.get("split") == "evaluation":
        print("WARNING: this API is in the evaluation set. Run it only with a frozen version.")
    run = Run(api["slug"], settings, label=args.label)
    try:
        sm = discover(api, settings, run)
    finally:
        path = run.close()
    totals = json.loads(path.read_text(encoding="utf-8"))["totals"]
    print(f"Run: {run.dir}")
    print(f"Sources: {sm['stats']['total']}  by agent: {sm['stats']['by_agent']}  "
          f"not seen in search: {sm['stats']['not_seen_in_search']}  off domain: {sm['stats']['off_domain']}")
    print(f"Next: python -m amint4api.recall {api['slug']}")
    if sm["agents_failed"]:
        print(f"Agents failed: {sm['agents_failed']} (see discovery/<agent>.json)")
    print(f"Searches: {totals['web_search_requests']}  tokens in/out: {totals['input_tokens']}/"
          f"{totals['output_tokens']}  long-tier requests: {totals['long_tier_requests']}  "
          f"cost: ${totals['cost_usd']:.4f}  time: {totals['seconds']}s")


if __name__ == "__main__":
    main()
