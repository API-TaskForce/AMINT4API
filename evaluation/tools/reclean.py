"""Rebuild the Markdown of a snapshot from its stored HTML (rendered when it was used, raw
otherwise) with the current `clean_html`, without downloading anything again. The HTML files are
not touched; `index.json` records the run.

    python evaluation/tools/reclean.py postmark 2026-12-13-js
"""
from __future__ import annotations

import gzip
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from amint4api.snapshot import clean_html  # noqa: E402


def main(slug: str, name: str) -> None:
    snap = ROOT / "evaluation" / "snapshots" / slug / name
    index_path = snap / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    changed = 0
    for p in index["pages"]:
        if "error" in p:
            continue
        src = snap / (f"{p['id']}.rendered.html.gz" if p.get("rendered") else f"{p['id']}.html.gz")
        if not src.exists():
            continue
        md = clean_html(gzip.decompress(src.read_bytes()).decode("utf-8", errors="replace"))
        if len(md) != p.get("md_chars"):
            changed += 1
        # same line endings as the pool was written with (CRLF on Windows), so that git sees only real changes
        with open(snap / f"{p['id']}.md", "w", encoding="utf-8", newline="\r\n") as fh:
            fh.write(md)
        p.update(md_chars=len(md), approx_tokens=len(md) // 4)
    ok = [p for p in index["pages"] if "error" not in p]
    index["stats"]["approx_tokens"] = sum(p.get("approx_tokens", 0) for p in ok)
    index.setdefault("recleaned", []).append({"utc": datetime.now(timezone.utc).isoformat(), "pages_changed": changed})
    index_path.write_text(json.dumps(index, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{snap}: {changed} pages changed, ~tokens {index['stats']['approx_tokens']}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
