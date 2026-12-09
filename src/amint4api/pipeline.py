"""The whole pipeline in one run: S1 discovery (search + crawl), S2 snapshot, S3 routing,
S4 extraction, S5 merge, S6 generation, all logged in one run folder (S7).

Snapshot modes
  new        S2 downloads the sources of this run into evaluation/snapshots/<api>/<today>/.
  pool       (decision D15) S2 uses a dated snapshot that already holds the pool of the API.
             S3 only reads the pages this run's S1 found, so the pipeline never sees a page it
             did not discover. A page found by S1 but not in the pool is downloaded into the
             pool (append-only, same date, recorded in the index and in run.json).
"""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from .config import EVALUATION_DIR, Settings
from .discovery import discover
from .extraction import extract
from .generation import generate
from .merge import run_merge
from .routing import route
from .runlog import Run
from .snapshot import _page, snapshot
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


def run_pipeline(api: dict, settings: Settings, pool_date: str | None = None, label: str = "run") -> tuple[Run, dict]:
    settings.discovery.crawl = True                      # decision D9
    run = Run(api["slug"], settings, label=label)
    out: dict = {}
    try:
        sm = discover(api, settings, run)                 # S1
        t0 = time.time()
        if pool_date:                                     # S2, pool mode
            snap = EVALUATION_DIR / "snapshots" / api["slug"] / pool_date
            if not (snap / "index.json").exists():
                raise FileNotFoundError(f"No snapshot {snap}")
            ids, added = extend_pool(snap, sm, run.run_id)
            run.meta["snapshot_mode"] = "pool"
            run.meta["pages_added_to_pool"] = [a["url"] for a in added]
        else:                                             # S2, new snapshot
            snap, _ = snapshot(sm, api["slug"])
            ids = None
            run.meta["snapshot_mode"] = "new"
        run.meta["snapshot"] = str(snap.relative_to(EVALUATION_DIR))
        run.stage("S2_snapshot", time.time() - t0, pages_of_this_run=len(ids) if ids is not None else len(sm["sources"]))
        routing = route(snap, settings, run, only=ids)    # S3
        extract(routing, snap, settings, run)             # S4
        run_merge(run.dir, settings, run)                 # S5
        registry = json.loads((run.dir / "registry.json").read_text(encoding="utf-8"))
        out["generation"] = generate(registry, api, snap.name, settings, run)   # S6
    finally:
        run.close()                                       # S7
    return run, out
