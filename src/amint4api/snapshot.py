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

from . import safe_network
from .config import EVALUATION_DIR
from .crawl import fetch
from .urls import with_www

# <template> holds inert markup that a browser never shows (client-side templates, components not
# yet mounted); a site can keep whole <main> elements in it (D28).
REMOVE_TAGS = ["script", "style", "noscript", "template", "svg", "iframe", "form", "button", "nav",
               "footer", "header", "aside"]
EMPTY_CHARS = 300          # below this, the page probably needs a browser to render
RENDER = True              # D16 iteration 3: S2 reads each page as a browser renders it
RENDER_TIMEOUT_MS = 30_000
IDLE_TIMEOUT_MS = 8_000
SETTLE_MS = 1_500          # after the network is idle, for widgets that fill in late


CONSENT_ATTR = re.compile(r"cookie|consent|gdpr|onetrust|optanon|\bcky-|cookieyes|cc-window|qc-cmp", re.I)


def _is_consent_banner(tag) -> bool:
    """A cookie or consent banner: its id or class says so and its text talks about cookies."""
    if tag.attrs is None:
        return False
    attrs = " ".join([tag.get("id") or ""] + list(tag.get("class") or []))
    return bool(CONSENT_ATTR.search(attrs)) and "cookie" in tag.get_text(" ", strip=True).lower()


def clean_html(html: str) -> str:
    """Main content as Markdown: drop scripts, styles, site navigation and cookie banners; keep tables."""
    soup = BeautifulSoup(html, "html.parser")
    page_chars = len(soup.get_text(" ", strip=True))
    for tag in soup(REMOVE_TAGS):
        # A header or footer inside main or article is part of the content (the title and summary
        # of a reference page), not the site's: keep it.
        if tag.name in ("header", "footer") and tag.find_parent(["main", "article"]) is not None:
            continue
        # A form that wraps the main content is the page itself (ASP.NET puts the whole page in one
        # form, with or without <main>): keep what it holds and drop only the form element (D22).
        if tag.name == "form" and (tag.find(["main", "article"]) is not None
                                   or len(tag.get_text(" ", strip=True)) > 0.5 * page_chars):
            tag.unwrap()
            continue
        tag.decompose()
    for tag in soup.find_all(_is_consent_banner):
        if not tag.decomposed:
            tag.decompose()
    # Content hidden with inline styles or the hidden attribute is not visible to a reader.
    for tag in soup.select('[hidden], [aria-hidden="true"], [style*="display:none"], [style*="display: none"]'):
        tag.decompose()
    root = soup.find("main") or soup.find("article") or soup.body or soup
    text = markdownify(str(root), heading_style="ATX", strip=["a", "img"])
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _page(src: dict, out_dir: Path) -> dict:
    url = src["url"]
    status, html = fetch(url)
    if (status != 200 or not html) and (alt := with_www(url)):     # D21: bare host refused
        alt_status, alt_html = fetch(alt)
        if alt_status == 200 and alt_html:
            url, status, html = alt, alt_status, alt_html
    entry = {"id": src["id"], "url": src["url"], "status": status,
             "fetched_utc": datetime.now(timezone.utc).isoformat()}
    if url != src["url"]:
        entry["fetched_url"] = url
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


BOT_CHECK = re.compile(r"just a moment|performing security verification|verify you are (?:a )?human|"
                       r"challenges\.cloudflare\.com|attention required|captcha", re.I)
MIN_KEPT = 0.5             # a rendered page with less than half the text of the raw one lost content


def apply_render(entry: dict, html: str, status: int | None, out_dir: Path) -> dict:
    """Replace the Markdown of a page by the one of its rendered HTML; the raw HTML stays. The raw
    Markdown is kept when the browser got an error, a bot check (never worked around) or a page
    with much less text than the plain GET."""
    def reject(reason: str) -> dict:
        entry.update(rendered=False, render_error=reason)
        return entry

    if not html or (status is not None and status >= 400):
        return reject(f"HTTP {status}" if status else "empty page")
    md = clean_html(html)
    title = re.search(r"<title[^>]*>(.*?)</title>", html[:5000], re.I | re.S)
    if BOT_CHECK.search(md[:1500]) or (title and BOT_CHECK.search(title.group(1))):   # visible text only
        return reject("bot check")
    if "error" not in entry and len(md) < MIN_KEPT * entry.get("md_chars", 0):
        return reject(f"rendered text shorter than raw ({len(md)} < {entry.get('md_chars', 0)})")
    raw = html.encode("utf-8")
    (out_dir / f"{entry['id']}.rendered.html.gz").write_bytes(gzip.compress(raw))
    (out_dir / f"{entry['id']}.md").write_text(md, encoding="utf-8")
    if "error" in entry:                       # the plain GET failed, the browser did not
        entry["raw_error"] = entry.pop("error")
        entry["status"] = status or 200
    entry.update(rendered=True, md_chars_raw=entry.get("md_chars", 0), rendered_sha256=hashlib.sha256(raw).hexdigest(),
                 md_chars=len(md), approx_tokens=len(md) // 4, needs_render=False)
    return entry


# Text that its container clips out of view (stacked digits of animated counters, the other
# positions of a slider) is not shown to a reader: drop it before taking the DOM. Content hidden
# with display or visibility stays, as in the raw HTML (collapsed sections a reader can open).
DROP_CLIPPED_JS = """() => {
  const clips = v => v === 'hidden' || v === 'clip';
  const drop = [];
  for (const el of document.body.querySelectorAll('*')) {
    const r = el.getBoundingClientRect();
    if (r.width === 0 && r.height === 0) continue;
    for (let a = el.parentElement; a && a !== document.body; a = a.parentElement) {
      const s = getComputedStyle(a);
      if (s.overflowX === 'visible' && s.overflowY === 'visible') continue;
      const b = a.getBoundingClientRect();
      const outY = clips(s.overflowY) && (r.bottom <= b.top || r.top >= b.bottom);
      const outX = clips(s.overflowX) && (r.right <= b.left || r.left >= b.right);
      // only small clipping boxes (counters, sliders): a scrolling page body is not one
      if (b.width > 0 && b.height > 0 && b.height <= 200 && (outY || outX)) drop.push(el);
      break;
    }
  }
  drop.forEach(el => el.remove());
  return drop.length;
}"""


# D29: a web component that draws its content in a frame inside its shadow root (a pricing table
# served by a payment provider) is part of the page a reader sees, but page.content() serialises
# neither shadow roots nor frames. The body of every visible frame that lives in a shadow root is
# copied into the page, right after the outermost element that hosts it, before the DOM is taken.
# A frame in the page itself (a video, a map, a captcha, an example of another site's page) is a
# separate document the page embeds, and stays out, as it did before D29.
FRAME_MIN_PX = 100         # smaller frames are widgets, trackers or controllers, not content
FRAME_MIN_CHARS = 40

IN_SHADOW_VISIBLE_JS = """(el) => {
  if (!(el.getRootNode() instanceof ShadowRoot)) return false;
  const s = getComputedStyle(el);
  return s.visibility !== 'hidden' && s.display !== 'none' && parseFloat(s.opacity || '1') > 0;
}"""

INSERT_FRAME_JS = """([el, html]) => {
  let host = el;
  for (let root = host.getRootNode(); root instanceof ShadowRoot; root = host.getRootNode()) host = root.host;
  const div = document.createElement('div');
  div.setAttribute('data-amint-frame', '');
  div.innerHTML = html;
  host.after(div);
}"""


def inline_frames(page) -> int:
    """Copy the body of every visible frame of a rendered page into the page; return how many."""
    n = 0
    for frame in page.frames:
        if frame == page.main_frame or frame.parent_frame != page.main_frame:
            continue
        try:
            el = frame.frame_element()
            if not el.evaluate(IN_SHADOW_VISIBLE_JS):
                continue
            box = el.bounding_box()
            if not box or box["width"] < FRAME_MIN_PX or box["height"] < FRAME_MIN_PX:
                continue
            body = frame.evaluate("() => document.body ? [document.body.innerHTML, document.body.innerText] : null")
            if not body or len(body[1].strip()) < FRAME_MIN_CHARS:
                continue
            page.evaluate(INSERT_FRAME_JS, [el, body[0]])
            n += 1
        except Exception:                      # noqa: BLE001 (a frame that navigated away or closed)
            continue
    return n


def render_pages(pages: list[dict], out_dir: Path) -> None:
    """Load every page in a headless browser, one after another, and keep what it shows."""
    try:
        from playwright.sync_api import TimeoutError as PlaywrightTimeout
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError("S2 renders pages with Playwright: run `pip install playwright` and "
                           "`python -m playwright install chromium`") from exc
    with sync_playwright() as pw:
        proxy = safe_network.current()
        browser = pw.chromium.launch(**(proxy.browser_options() if proxy else {}))
        ctx = browser.new_context(viewport={"width": 1366, "height": 900})   # the browser's own user agent
        page = ctx.new_page()
        for entry in pages:
            status = None
            target = entry.get("fetched_url") or ("error" in entry and with_www(entry["url"])) or entry["url"]  # D21
            try:
                resp = page.goto(target, wait_until="load", timeout=RENDER_TIMEOUT_MS)
                status = resp.status if resp else None
            except PlaywrightTimeout:
                pass                           # keep what has loaded so far
            except Exception as exc:           # noqa: BLE001
                entry.update(rendered=False, render_error=type(exc).__name__)
                continue
            try:                               # scripts that fill the page after `load`
                page.wait_for_load_state("networkidle", timeout=IDLE_TIMEOUT_MS)
            except PlaywrightTimeout:
                pass                           # pages with endless polling never go idle
            page.wait_for_timeout(SETTLE_MS)
            try:
                entry["clipped_removed"] = page.evaluate(DROP_CLIPPED_JS)
            except Exception:                  # noqa: BLE001
                entry["clipped_removed"] = None
            entry["frames_inlined"] = inline_frames(page)
            try:
                html = page.content()
            except Exception as exc:           # noqa: BLE001
                entry.update(rendered=False, render_error=type(exc).__name__)
                continue
            apply_render(entry, html, status, out_dir)
            print(f"  S2 render {entry['id']}: " + ("ok" if entry.get("rendered") else f"raw kept ({entry.get('render_error')})"),
                  flush=True)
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
