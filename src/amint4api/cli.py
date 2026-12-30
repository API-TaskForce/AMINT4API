"""Command line.

    amint4api datasheet --name "Example API" --url https://example.com/pricing --workdir out

The other commands are the ones of the experiment, and need a source checkout:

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
from .generation import generate
from .merge import run_merge
from .pipeline import run_pipeline
from . import ExtractionError, __version__, extract_datasheet
from .recall import routing_recall
from .routing import route
from .score import score_files, table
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


def latest_with(slug: str, filename: str, hint: str) -> Path:
    runs = sorted(d for d in (EVALUATION_DIR / "runs").glob(f"*/{slug}/*") if (d / filename).exists())
    if not runs:
        sys.exit(f"No run with {filename} for '{slug}'. Run: python -m amint4api.cli {hint} {slug}")
    return runs[-1]


def run_merge_cmd(slug: str) -> None:
    load_api(slug)
    settings = Settings()
    extract_dir = latest_with(slug, "facts/summary.json", "extract")
    run = Run(slug, settings, label="merge")
    run.meta["extract_run"] = str(extract_dir.relative_to(EVALUATION_DIR))
    try:
        reg = run_merge(extract_dir, settings, run)
    finally:
        path = run.close()
    totals = json.loads(path.read_text(encoding="utf-8"))["totals"]
    st = reg["stats"]
    print(f"Run: {run.dir}")
    print(f"From extraction run: {extract_dir.name}")
    print(f"Facts in: {st['input_facts']}  dropped: {st['dropped']}")
    print(f"Merged facts: {st['merged']}  with conflicting values: {st['conflicts']}")
    print(f"By kind: {st['by_kind']}")
    print(f"Cost: ${totals['cost_usd']:.4f}  time: {totals['seconds']}s")


def run_generate_cmd(slug: str) -> None:
    api = load_api(slug)
    settings = Settings()
    merge_dir = latest_with(slug, "registry.json", "merge")
    registry = json.loads((merge_dir / "registry.json").read_text(encoding="utf-8"))
    date = latest_snapshot(slug).name
    run = Run(slug, settings, label="generate")
    run.meta["merge_run"] = str(merge_dir.relative_to(EVALUATION_DIR))
    try:
        result = generate(registry, api, date, settings, run)
    finally:
        path = run.close()
    totals = json.loads(path.read_text(encoding="utf-8"))["totals"]
    print(f"Run: {run.dir}")
    print(f"From merge run: {merge_dir.name}")
    print(f"Datasheet: {run.dir / 'datasheet.yaml'}")
    print(f"Valid: {result['valid']}  correction rounds: {result['fix_attempts']}")
    for e in result["errors"][:15]:
        print(f"    error: {e}")
    for w in result["warnings"]:
        print(f"    warning: {w[:400]}")
    print(f"Cost: ${totals['cost_usd']:.4f}  long-tier requests: {totals['long_tier_requests']}  "
          f"time: {totals['seconds']}s")


def pool_cmd(slug: str, from_pool: str | None = None, name: str | None = None) -> None:
    from .pipeline import _exploration_urls, build_pool, discovery_runs
    api = load_api(slug)
    if api.get("split") == "evaluation" and "dev" in __version__:
        sys.exit(f"'{slug}' is an evaluation API and this is a development version ({__version__}).")
    if from_pool:                     # the same S1 runs as an earlier pool, downloaded again
        old = json.loads((EVALUATION_DIR / "snapshots" / slug / from_pool / "pool.json").read_text(encoding="utf-8"))
        runs = []
        for r in old["runs"]:
            found = sorted(d for d in (EVALUATION_DIR / "runs").glob(f"*/{slug}/{r}") if (d / "sourcemap.json").exists())
            if not found:
                sys.exit(f"S1 run {r} of the pool {from_pool} not found under evaluation/runs")
            runs.append(found[0])
    else:
        runs = discovery_runs(slug)
    extra = _exploration_urls(slug)
    snap, index = build_pool(slug, runs, extra, name=name)
    pool = json.loads((snap / "pool.json").read_text(encoding="utf-8"))
    print(f"Pool: {snap}")
    print(f"S1 runs: {pool['runs']}")
    print(f"URLs: {len(pool['sources'])}  only in the exploration: {pool['only_exploration']}  "
          f"downloaded: {index['stats']['ok']}  failed: {index['stats']['failed']}  "
          f"needs render: {index['stats']['needs_render']}  ~tokens: {index['stats']['approx_tokens']}")
    if index.get("rendered"):
        print(f"Rendered: {index['stats']['rendered']}  render failed: {index['stats']['render_failed']}")


def run_all_cmd(slug: str, pool: str | None, reuse_discovery: bool = False, discovery_from: str | None = None) -> None:
    api = load_api(slug)
    if api.get("split") == "evaluation" and "dev" in __version__:
        sys.exit(f"'{slug}' is an evaluation API and this is a development version ({__version__}).")
    run, out = run_pipeline(api, Settings(), pool_date=pool, reuse_discovery=reuse_discovery,
                            discovery_from=discovery_from)
    meta = json.loads((run.dir / "run.json").read_text(encoding="utf-8"))
    totals, stages = meta["totals"], meta["stages"]
    print(f"Run: {run.dir}")
    if meta.get("discovery_reused_from"):
        if meta.get("discovery_cost_usd") is not None:
            print(f"S1 reused from {meta['discovery_reused_from']} (${meta['discovery_cost_usd']:.4f}, "
                  f"{meta['discovery_seconds']:.0f}s, not included in the totals below)")
        else:
            print(f"S1 reused from {meta['discovery_reused_from']} (a full run; its S1 cost is in that run)")
    print(f"Snapshot: {meta.get('snapshot')} ({meta.get('snapshot_mode')})  "
          f"pages added to the pool: {len(meta.get('pages_added_to_pool', []))}")
    for name, st in stages.items():
        print(f"  {name:16} {st['seconds']:>7.1f}s  " + "  ".join(f"{k}={v}" for k, v in st.items()
                                                                if k != "seconds" and not isinstance(v, (dict, list))))
    gen = out.get("generation") or {}
    print(f"Datasheet valid: {gen.get('valid')}  correction rounds: {gen.get('fix_attempts')}")
    if (EVALUATION_DIR / "references" / slug / "sources.yaml").exists():
        from .recall import recall
        r = recall(run.dir)
        print(f"Discovery recall: essential {r['recall_essential']}  A {r['recall_A']}  B {r['recall_B']}")
    if (EVALUATION_DIR / "references" / slug / "datasheet.yaml").exists() and gen.get("valid"):
        _score_one(slug, run.dir)
    print(f"Cost: ${totals['cost_usd']:.4f}  searches: {totals['web_search_requests']}  "
          f"long-tier requests: {totals['long_tier_requests']}  cut calls: {totals['truncated_calls']}  "
          f"time: {totals['seconds']:.0f}s")


def run_score_cmd(slug: str, all_runs: bool = False) -> None:
    if all_runs:
        dirs = sorted(p.parent for p in (EVALUATION_DIR / "runs").glob(f"*/{slug}/*/datasheet.yaml"))
        for d in dirs:
            val = d / "validation.json"
            if val.exists() and not json.loads(val.read_text(encoding="utf-8")).get("valid"):
                print(f"Skipped {d.name}: its Datasheet is not valid\n")
                continue
            _score_one(slug, d)
            print()
        return
    _score_one(slug, latest_with(slug, "datasheet.yaml", "generate"))


def _score_one(slug: str, gen_dir: Path) -> None:
    reference = EVALUATION_DIR / "references" / slug / "datasheet.yaml"
    result = score_files(gen_dir / "datasheet.yaml", reference)
    result["generated"] = str(gen_dir.relative_to(EVALUATION_DIR))
    result["reference"] = str(reference.relative_to(EVALUATION_DIR))
    out = EVALUATION_DIR / "scores" / gen_dir.relative_to(EVALUATION_DIR / "runs")
    out = out.with_name(out.name + ".json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Generated: {gen_dir.name}")
    print(table(result))
    print(f"Score file: {out}")


def datasheet_cmd(name: str, url: str, workdir: str, domains: list[str] | None, max_cost: float | None) -> None:
    """Exit code: 0 with a valid Datasheet, 2 with an invalid one, 1 with an error."""
    try:
        r = extract_datasheet(name, url, workdir, domains=domains, max_cost_usd=max_cost, on_progress=lambda p: print(
            f"{p.stage} {p.state}  ${p.cost_usd:.4f}", flush=True))
    except ExtractionError as exc:
        print(f"{type(exc).__name__}: {exc}\nCost: ${exc.cost_usd:.4f}", file=sys.stderr)
        sys.exit(1)
    print(f"Datasheet: {Path(workdir).resolve() / 'datasheet.yaml'} (generated: review it before using it)")
    print(f"Valid: {r.valid}  facts: {len(r.facts)}  conflicts: {len(r.conflicts)}")
    for e in r.errors:
        print(f"    error: {e}")
    if r.incomplete:
        print("INCOMPLETE: some information could not be read.")
    for f in r.failed_calls:
        print(f"    failed call: {f['stage']} {f['url'] or ''} {f['reason'][:300]}")
    for f in r.failed_pages:
        print(f"    failed page: {f['url']} {f['reason']}")
    print(f"Cost: ${r.cost_usd:.4f}  time: {r.seconds:.0f}s  version: {r.package_version} (from {r.base_version})  "
          f"model: {r.model}")
    if not r.valid:
        sys.exit(2)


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
    m = sub.add_parser("merge", help="S5: merge the facts of the latest extraction run")
    m.add_argument("api", help="slug in evaluation/apis.yaml")
    g = sub.add_parser("generate", help="S6: write and validate the Datasheet from the latest registry")
    g.add_argument("api", help="slug in evaluation/apis.yaml")
    sc = sub.add_parser("score", help="RQ1: score the latest generated Datasheet against the reference")
    sc.add_argument("api", help="slug in evaluation/apis.yaml")
    sc.add_argument("--all", action="store_true", help="score every generate run of the API, not only the latest")
    ra = sub.add_parser("run", help="S1-S6 in one run (crawl on), then the score if there is a reference")
    ra.add_argument("api", help="slug in evaluation/apis.yaml")
    ra.add_argument("--pool", metavar="DATE", help="use the pooled snapshot of that date (D15); S3 reads only "
                                                    "the pages this run discovered")
    ra.add_argument("--reuse-discovery", action="store_true",
                    help="with --pool: take S1 from the next unused S1 run of the pool instead of searching again (D15)")
    ra.add_argument("--discovery-from", metavar="RUN",
                    help="with --pool: take S1 from this run (any version), to repeat S3-S6 on the same input")
    po = sub.add_parser("pool", help="D12: one dated snapshot with every S1 run of this version and the exploration")
    po.add_argument("api", help="slug in evaluation/apis.yaml")
    po.add_argument("--from", dest="from_pool", metavar="NAME",
                    help="take the S1 runs of that earlier pool (any version) instead of this version's")
    po.add_argument("--name", metavar="NAME", help="folder name of the new pool (default: today's date)")
    ds = sub.add_parser("datasheet", help="generate the Datasheet of any API from its name and URL")
    ds.add_argument("--name", required=True)
    ds.add_argument("--url", required=True, help="pricing page")
    ds.add_argument("--workdir", required=True, help="new or empty folder for every file")
    ds.add_argument("--domain", action="append", help="official domain; repeat it for several (default: the one of the URL)")
    ds.add_argument("--max-cost", type=float, metavar="USD", help="stop when this cost is reached")
    args = p.parse_args(argv)
    if args.cmd == "datasheet":
        return datasheet_cmd(args.name, args.url, args.workdir, args.domain, args.max_cost)
    if args.cmd == "pool":
        return pool_cmd(args.api, args.from_pool, args.name)
    if args.cmd == "run":
        if (args.reuse_discovery or args.discovery_from) and not args.pool:
            sys.exit("--reuse-discovery and --discovery-from need --pool DATE.")
        return run_all_cmd(args.api, args.pool, args.reuse_discovery, args.discovery_from)
    if args.cmd == "score":
        return run_score_cmd(args.api, args.all)
    if args.cmd == "generate":
        return run_generate_cmd(args.api)
    if args.cmd == "merge":
        return run_merge_cmd(args.api)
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
