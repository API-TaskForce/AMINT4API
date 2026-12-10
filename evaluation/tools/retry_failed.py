"""Retry the pages of a pooled snapshot that failed to download (evaluation tooling, not S2).

Same fetcher, user agent and cleaning as S2 (amint4api.snapshot._page), but one page at a
time with a pause, because some sites refuse bursts. Page ids do not change. Each retried
entry keeps its first error in `first_error` and gets `retried_utc`; pages that still fail
stay failed. Must be run before the reference is written and before any `run` on the pool.

    python evaluation/tools/retry_failed.py mailgun 2026-12-10
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone

from amint4api.config import EVALUATION_DIR
from amint4api.snapshot import _page


def main(slug: str, date: str, pause: float = 4.0, attempts: int = 2) -> None:
    snap = EVALUATION_DIR / "snapshots" / slug / date
    path = snap / "index.json"
    index = json.loads(path.read_text(encoding="utf-8"))
    failed = [i for i, p in enumerate(index["pages"]) if "error" in p]
    print(f"{len(failed)} failed pages in {snap}")
    recovered = 0
    for n, i in enumerate(failed, 1):
        old = index["pages"][i]
        new = old
        for _ in range(attempts):
            time.sleep(pause)
            new = _page({"id": old["id"], "url": old["url"]}, snap)
            if "error" not in new:
                break
        new["first_error"] = old.get("first_error", old["error"])
        new["retried_utc"] = datetime.now(timezone.utc).isoformat()
        for k in ("added_by_run", "added_utc"):
            if k in old:
                new[k] = old[k]
        index["pages"][i] = new
        recovered += "error" not in new
        print(f"  [{n}/{len(failed)}] {old['id']} {new.get('error', 'ok')}  {old['url']}")
    ok = [p for p in index["pages"] if "error" not in p]
    index["stats"].update(ok=len(ok), failed=len(index["pages"]) - len(ok),
                          needs_render=sum(p.get("needs_render", False) for p in ok),
                          approx_tokens=sum(p.get("approx_tokens", 0) for p in ok),
                          retry={"utc": datetime.now(timezone.utc).isoformat(), "tried": len(failed),
                                 "recovered": recovered, "pause_s": pause, "attempts": attempts})
    path.write_text(json.dumps(index, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Recovered {recovered} of {len(failed)}; still failed: {len(failed) - recovered}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
