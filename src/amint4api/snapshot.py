"""S2 Snapshot: download every source of a run, clean it and store it with its date (code, no LLM).

The snapshot freezes the input: the reference Datasheet and every later stage read the same
text. Raw HTML is stored gzipped; the cleaned Markdown is what the LLM stages read.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from bs4 import BeautifulSoup
from markdownify import markdownify

from .config import EVALUATION_DIR
from .crawl import fetch

REMOVE_TAGS = ["script", "style", "noscript", "svg", "iframe", "form", "button", "nav", "footer",
               "header", "aside"]
EMPTY_CHARS = 300          # below this, the page probably needs a browser to render


def clean_html(html: str) -> str:
    """Main content as Markdown: drop scripts, styles and site navigation; keep tables."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(REMOVE_TAGS):
        tag.decompose()
    # Content hidden with inline styles or the hidden attribute is not visible to a reader.
    for tag in soup.select('[hidden], [aria-hidden="true"], [style*="display:none"], [style*="display: none"]'):
        tag.decompose()
    root = soup.find("main") or soup.find("article") or soup.body or soup
    text = markdownify(str(root), heading_style="ATX", strip=["a", "img"])
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _page(src: dict, out_dir: Path) -> dict:
    status, html = fetch(src["url"])
    entry = {"id": src["id"], "url": src["url"], "status": status,
             "fetched_utc": datetime.now(timezone.utc).isoformat()}
    if status != 200 or not html:
        entry["error"] = f"HTTP {status}"
        return entry
    md = clean_html(html)
    raw = html.encode("utf-8")
    (out_dir / f"{src['id']}.html.gz").write_bytes(gzip.compress(raw))
    (out_dir / f"{src['id']}.md").write_text(md, encoding="utf-8")
    entry.update(sha256=hashlib.sha256(raw).hexdigest(), html_bytes=len(raw), md_chars=len(md),
                 approx_tokens=len(md) // 4, needs_render=len(md) < EMPTY_CHARS)
    return entry


def snapshot(sourcemap: dict, api_slug: str, date: str | None = None, workers: int = 4,
             base: Path | None = None) -> tuple[Path, dict]:
    """Download the sources of a source map into evaluation/snapshots/<api>/<date>/."""
    date = date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    out_dir = (base or EVALUATION_DIR / "snapshots") / api_slug / date
    if (out_dir / "index.json").exists():
        raise FileExistsError(f"Snapshot {out_dir} already exists; snapshots are never overwritten.")
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pages = list(pool.map(lambda s: _page(s, out_dir), sourcemap["sources"]))
    ok = [p for p in pages if "error" not in p]
    index = {
        "api": api_slug,
        "date": date,
        "pages": pages,
        "stats": {
            "sources": len(pages),
            "ok": len(ok),
            "failed": len(pages) - len(ok),
            "needs_render": sum(p.get("needs_render", False) for p in ok),
            "approx_tokens": sum(p.get("approx_tokens", 0) for p in ok),
            "seconds": round(time.time() - t0, 3),
        },
    }
    (out_dir / "index.json").write_text(json.dumps(index, indent=2, ensure_ascii=False), encoding="utf-8")
    return out_dir, index
