"""Command line.

    python -m amint4api.cli discover mailersend
"""
from __future__ import annotations

import argparse
import json
import sys

import yaml
from dotenv import load_dotenv

from .config import EVALUATION_DIR, SEARCH_TOOLS, Settings
from .discovery import discover
from .runlog import Run


def load_api(slug: str) -> dict:
    apis = yaml.safe_load((EVALUATION_DIR / "apis.yaml").read_text(encoding="utf-8"))["apis"]
    for api in apis:
        if api["slug"] == slug:
            return api
    sys.exit(f"Unknown API '{slug}'. Known: {', '.join(a['slug'] for a in apis)}")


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
    args = p.parse_args(argv)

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
