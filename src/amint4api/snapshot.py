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
RENDER = True              # D16 iteration 3: S2 reads each page as a browser renders it
RENDER_TIMEOUT_MS = 45_000
SETTLE_MS = 1_500          # after the network is idle, for widgets that fill in late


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


def apply_render(entry: dict, html: str, status: int | None, out_dir: Path) -> dict:
    """Replace the Markdown of a page by the one of its rendered HTML; the raw HTML stays."""
    if not html or (status is not None and status >= 400):
        entry["render_error"] = f"HTTP {status}" if status else "empty page"
        entry["rendered"] = False
        return entry
    md = clean_html(html)
    raw = html.encode("utf-8")
    (out_dir / f"{entry['id']}.rendered.html.gz").write_bytes(gzip.compress(raw))
    (out_dir / f"{entry['id']}.md").write_text(md, encoding="utf-8")
    if "error" in entry:                       # the plain GET failed, the browser did not
        entry["raw_error"] = entry.pop("error")
        entry["status"] = status or 200
    entry.update(rendered=True, md_chars_raw=entry.get("md_chars", 0), rendered_sha256=hashlib.sha256(raw).hexdigest(),
                 md_chars=len(md), approx_tokens=len(md) // 4, needs_render=False)
    return entry


def render_pages(pages: list[dict], out_dir: Path) -> None:
    """Load every page in a headless browser, one after another, and keep what it shows."""
    try:
        from playwright.sync_api import TimeoutError as PlaywrightTimeout
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError("S2 renders pages with Playwright: run `pip install playwright` and "
                           "`python -m playwright install chromium`") from exc
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1366, "height": 900})   # the browser's own user agent
        page = ctx.new_page()
        for entry in pages:
            status = None
            try:
                resp = page.goto(entry["url"], wait_until="networkidle", timeout=RENDER_TIMEOUT_MS)
                status = resp.status if resp else None
            except PlaywrightTimeout:
                pass                           # keep what has loaded so far
            except Exception as exc:           # noqa: BLE001
                entry.update(rendered=False, render_error=type(exc).__name__)
                continue
            page.wait_for_timeout(SETTLE_MS)
            try:
                html = page.content()
            except Exception as exc:           # noqa: BLE001
                entry.update(rendered=False, render_error=type(exc).__name__)
                continue
            apply_render(entry, html, status, out_dir)
        browser.close()


def snapshot(sourcemap: dict, api_slug: str, date: str | None = None, workers: int = 4,
             base: Path | None = None, name: str | None = None, render: bool = RENDER,
             next_free: bool = False) -> tuple[Path, dict]:
    """Download the sources of a source map into evaluation/snapshots/<api>/<name or date>/.
    With `next_free`, a taken folder name gets a suffix (-2, -3, ...) instead of an error."""
    date = date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    root = (base or EVALUATION_DIR / "snapshots") / api_slug
    out_dir = root / (name or date)
    n = 2
    while next_free and (out_dir / "index.json").exists():
        out_dir = root / f"{name or date}-{n}"
        n += 1
    if (out_dir / "index.json").exists():
        raise FileExistsError(f"Snapshot {out_dir} already exists; snapshots are never overwritten.")
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pages = list(pool.map(lambda s: _page(s, out_dir), sourcemap["sources"]))
    if render:
        render_pages(pages, out_dir)
    ok = [p for p in pages if "error" not in p]
    index = {
        "api": api_slug,
        "date": date,
        "rendered": render,
        "pages": pages,
        "stats": {
            "sources": len(pages),
            "ok": len(ok),
            "failed": len(pages) - len(ok),
            "needs_render": sum(p.get("needs_render", False) for p in ok),
            "rendered": sum(p.get("rendered", False) for p in ok),
            "render_failed": sum(p.get("rendered") is False for p in pages),
            "approx_tokens": sum(p.get("approx_tokens", 0) for p in ok),
            "seconds": round(time.time() - t0, 3),
        },
    }
    (out_dir / "index.json").write_text(json.dumps(index, indent=2, ensure_ascii=False), encoding="utf-8")
    return out_dir, index
