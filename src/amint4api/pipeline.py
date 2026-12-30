"""The whole pipeline in one run: S1 discovery (search + crawl), S2 snapshot, S3 routing,
S4 extraction, S5 merge, S6 generation, all logged in one run folder (S7).

Snapshot modes
  new        S2 downloads the sources of this run into evaluation/snapshots/<api>/<today>/.
  pool       (decision D15) S2 uses a dated snapshot that already holds the pool of the API.
             S3 only reads the pages this run's S1 found, so the pipeline never sees a page it
             did not discover. A page found by S1 but not in the pool is downloaded into the
             pool (append-only, same date, recorded in the index and in run.json).

Pool construction (decisions D12 and D15)
  build_pool joins the sources of the S1 runs of an API with the URLs of an independent
  exploration (evaluation/references/<api>/exploration.yaml) and downloads them into one dated
  snapshot. pool.json, next to the index, records which run or exploration found each URL.
  With reuse_discovery, run_pipeline takes S1 from one of those runs instead of searching
  again, so S3-S6 run on exactly the judged pool and no page is added afterwards.
"""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import yaml

from . import __version__
from .config import EVALUATION_DIR, Settings
from .discovery import discover, discover_union, union_sourcemaps
from .errors import NoSourcesFound
from .extraction import extract
from .generation import generate
from .merge import load_facts, run_merge
from .routing import route
from .runlog import Run
from .snapshot import _page, render_pages, snapshot
from .urls import normalize_url


def _key(url: str) -> str:
    u = normalize_url(url)
    return u[:-5] if u.endswith(".html") else u


def extend_pool(snapshot_dir: Path, sourcemap: dict, run_id: str, workers: int = 4) -> tuple[set[str], list[dict]]:
    """Page ids of the pool for the URLs of this source map; missing URLs are added to the pool."""
    index_path = snapshot_dir / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    by_url = {_key(p["url"]): p for p in index["pages"]}
    ids, missing = set(), []
    for s in sourcemap["sources"]:
        p = by_url.get(_key(s["url"]))
        if p is not None:
            ids.add(p["id"])
        else:
            missing.append(s)
    added = []
    if missing:
        n = max(int(p["id"].lstrip("S")) for p in index["pages"]) if index["pages"] else 0
        todo = [{"id": f"S{n + i + 1:02d}", "url": s["url"]} for i, s in enumerate(missing)]
        with ThreadPoolExecutor(max_workers=workers) as pool:
            added = list(pool.map(lambda s: _page(s, snapshot_dir), todo))
        if index.get("rendered"):                     # a rendered pool stays rendered
            render_pages(added, snapshot_dir)
        for a in added:
            a["added_by_run"] = run_id
            a["added_utc"] = datetime.now(timezone.utc).isoformat()
        index["pages"].extend(added)
        ok = [p for p in index["pages"] if "error" not in p]
        index["stats"].update(sources=len(index["pages"]), ok=len(ok), failed=len(index["pages"]) - len(ok),
                              approx_tokens=sum(p.get("approx_tokens", 0) for p in ok))
        index_path.write_text(json.dumps(index, indent=2, ensure_ascii=False), encoding="utf-8")
        ids |= {a["id"] for a in added if "error" not in a}
    return ids, added


def discovery_runs(api_slug: str) -> list[Path]:
    """S1-only runs of this version for the API (a source map and nothing after it), oldest first."""
    base = EVALUATION_DIR / "runs" / __version__ / api_slug
    return sorted(d for d in base.glob("*") if (d / "sourcemap.json").exists() and not (d / "routing.json").exists())


def _exploration_urls(api_slug: str) -> list[str]:
    path = EVALUATION_DIR / "references" / api_slug / "exploration.yaml"
    if not path.exists():
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return [u if isinstance(u, str) else u["url"] for u in data.get("urls", [])]


def build_pool(api_slug: str, run_dirs: list[Path], extra_urls: list[str], date: str | None = None,
               name: str | None = None) -> tuple[Path, dict]:
    """One dated snapshot with the union of the S1 runs and the exploration (D12)."""
    if not run_dirs:
        raise ValueError(f"No S1 runs for {api_slug}: run `discover {api_slug} --crawl` first.")
    found: dict[str, dict] = {}
    for d in run_dirs:
        for s in json.loads((d / "sourcemap.json").read_text(encoding="utf-8"))["sources"]:
            found.setdefault(_key(s["url"]), {"url": s["url"], "found_by": []})["found_by"].append(d.name)
    for u in extra_urls:
        found.setdefault(_key(u), {"url": u, "found_by": []})["found_by"].append("exploration")
    sources = [{"id": f"S{i + 1:02d}", **v} for i, v in enumerate(found.values())]
    snap, index = snapshot({"sources": [{"id": s["id"], "url": s["url"]} for s in sources]}, api_slug, date, name=name)
    pool = {"api": api_slug, "date": index["date"], "pipeline_version": __version__,
            "runs": [d.name for d in run_dirs], "exploration_urls": len(extra_urls),
            "only_exploration": sum(s["found_by"] == ["exploration"] for s in sources),
            "sources": sources}
    (snap / "pool.json").write_text(json.dumps(pool, indent=2, ensure_ascii=False), encoding="utf-8")
    return snap, index


def next_discovery(api_slug: str, snap: Path) -> Path:
    """The first S1 run of the pool that no run of this version has reused yet."""
    pool = json.loads((snap / "pool.json").read_text(encoding="utf-8"))
    base = EVALUATION_DIR / "runs" / __version__ / api_slug
    used = set()
    for rj in base.glob("*/run.json"):
        used.add(json.loads(rj.read_text(encoding="utf-8")).get("discovery_reused_from"))
    for name in pool["runs"]:
        if name not in used:
            # The S1 run lives under the version that made it, not necessarily this one.
            found = sorted(d for d in (EVALUATION_DIR / "runs").glob(f"*/{api_slug}/{name}")
                           if (d / "sourcemap.json").exists())
            if not found:
                raise FileNotFoundError(f"S1 run {name} of the pool {snap.name} not found under evaluation/runs")
            return found[0]
    raise RuntimeError(f"Every S1 run of the pool {snap.name} has already been reused.")


def find_run(api_slug: str, name: str) -> Path:
    """A run with a source map, under any version."""
    found = sorted(d for d in (EVALUATION_DIR / "runs").glob(f"*/{api_slug}/{name}") if (d / "sourcemap.json").exists())
    if not found:
        raise FileNotFoundError(f"No run {name} with a source map under evaluation/runs/*/{api_slug}")
    return found[0]


def _need(found, message: str, failed_pages: list[dict] | None = None) -> None:
    if not found:
        listed = "".join(f"\n- {p['url']}: {p['reason']}" for p in failed_pages or [])
        raise NoSourcesFound(message + listed, failed_pages)


def run_pipeline(api: dict, settings: Settings, pool_date: str | None = None, label: str = "run",
                 reuse_discovery: bool = False, discovery_from: str | None = None,
                 workdir: Path | None = None) -> tuple[Run, dict]:
    """With `workdir`, a standalone extraction: every file goes to that folder, and it stops as soon as
    there is nothing to read. Without it, a run of the experiment, as in v2.6.0."""
    settings.discovery.crawl = True                      # decision D9
    if (reuse_discovery or discovery_from) and not pool_date:
        raise ValueError("reusing an S1 run needs a pool date.")
    srcs = None
    if discovery_from:                                    # fixed S1 run(s), to measure the variance of S3-S6
        srcs = [find_run(api["slug"], n.strip()) for n in discovery_from.split(",") if n.strip()]
        src = srcs[0]
    else:
        src = next_discovery(api["slug"], EVALUATION_DIR / "snapshots" / api["slug"] / pool_date) if reuse_discovery else None
    run = Run(api["slug"], settings, label=label, folder=workdir)
    root = workdir or EVALUATION_DIR
    control = settings.llm.control
    report = control.report if control else lambda stage, state: None
    out: dict = {}
    try:
        report("discovery", "started")
        if srcs and len(srcs) > 1:                        # S1, the union of several reused runs (v2.3.0)
            maps = [json.loads((d / "sourcemap.json").read_text(encoding="utf-8")) for d in srcs]
            sm = union_sourcemaps(maps, [d.name for d in srcs])
            run.write_json("sourcemap.json", sm)
            run.meta["discovery_reused_from"] = ",".join(d.name for d in srcs)
            run.meta["discovery_fixed"] = True
            run.meta["discovery_cost_usd"] = None
            run.meta["discovery_seconds"] = None
            run.stage("S1_discovery", 0.0, sources=sm["stats"]["total"], reused_from=run.meta["discovery_reused_from"],
                      in_every_pass=sm["stats"]["in_every_pass"])
        elif src is not None:                             # S1, reused from the pool (D15)
            sm = json.loads((src / "sourcemap.json").read_text(encoding="utf-8"))
            run.write_json("sourcemap.json", sm)
            s1 = json.loads((src / "run.json").read_text(encoding="utf-8"))
            s1_only = not (src / "routing.json").exists()     # a full run's totals are not the cost of its S1
            run.meta["discovery_reused_from"] = src.name
            run.meta["discovery_fixed"] = bool(discovery_from)
            run.meta["discovery_cost_usd"] = s1["totals"]["cost_usd"] if s1_only else None
            run.meta["discovery_seconds"] = s1["totals"]["seconds"] if s1_only else None
            run.stage("S1_discovery", 0.0, sources=sm["stats"]["total"], reused_from=src.name)
        else:
            sm = discover_union(api, settings, run)       # S1 (passes, v2.3.0)
        if workdir:
            _need(sm["sources"], "no page about the API was found")
        report("discovery", "finished")
        report("snapshot", "started")
        t0 = time.time()
        if pool_date:                                     # S2, pool mode
            snap = EVALUATION_DIR / "snapshots" / api["slug"] / pool_date
            if not (snap / "index.json").exists():
                raise FileNotFoundError(f"No snapshot {snap}")
            ids, added = extend_pool(snap, sm, run.run_id)
            run.meta["snapshot_mode"] = "pool"
            run.meta["pages_added_to_pool"] = [a["url"] for a in added]
        else:                                             # S2, new snapshot
            snap, _ = snapshot(sm, api["slug"], next_free=True, base=workdir and workdir / "snapshots")
            ids = None
            run.meta["snapshot_mode"] = "new"
        run.meta["snapshot"] = str(snap.relative_to(root))
        run.stage("S2_snapshot", time.time() - t0, pages_of_this_run=len(ids) if ids is not None else len(sm["sources"]))
        if workdir:
            pages = json.loads((snap / "index.json").read_text(encoding="utf-8"))["pages"]
            _need(any("error" not in p for p in pages), "no page could be read",
                  [{"url": p["url"], "reason": p["error"]} for p in pages if "error" in p])
        report("snapshot", "finished")
        report("routing", "started")
        routing = route(snap, settings, run, only=ids)    # S3
        if workdir:
            _need(routing["stats"]["kept"], "no page has information about plans or limits")
        report("routing", "finished")
        report("extraction", "started")
        extract(routing, snap, settings, run)             # S4
        if workdir:
            _need(load_facts(run.dir)[0], "no fact about plans or limits was found")
        report("extraction", "finished")
        report("merge", "started")
        run_merge(run.dir, settings, run)                 # S5
        report("merge", "finished")
        report("generation", "started")
        registry = json.loads((run.dir / "registry.json").read_text(encoding="utf-8"))
        snap_date = json.loads((snap / "index.json").read_text(encoding="utf-8")).get("date", snap.name)
        out["generation"] = generate(registry, api, snap_date, settings, run)   # S6
        report("generation", "finished")
    finally:
        run.close()                                       # S7
    return run, out
