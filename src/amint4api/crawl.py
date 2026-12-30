"""Candidate URLs from the seed page and the sitemaps of the official domains (code, no LLM).

Used by S1 when `--crawl` is on: the candidates are then classified by one LLM call and
merged with the results of the search agents.
"""
from __future__ import annotations

import re
import time
import urllib.request
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from . import safe_network
from .urls import normalize_url, on_domains

USER_AGENT = "amint4api/2.0 (research prototype; +https://github.com/API-TaskForce/AMINT4API)"
SKIP_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico", ".css", ".js",
                   ".json", ".xml", ".zip", ".mp4", ".woff", ".woff2", ".ttf")
LOC = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.I)


def fetch(url: str, timeout: float = 20.0) -> tuple[int, str]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    proxy = safe_network.current()
    open_url = proxy.opener.open if proxy else urllib.request.urlopen
    try:
        with open_url(req, timeout=timeout) as resp:
            raw = resp.read(10_000_000)
            charset = resp.headers.get_content_charset() or "utf-8"
            return resp.status, raw.decode(charset, errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception:
        return 0, ""


class _Links(HTMLParser):
    def __init__(self, base: str):
        super().__init__()
        self.base, self.links = base, []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href")
            if href and not href.startswith(("mailto:", "tel:", "javascript:", "#")):
                self.links.append(urljoin(self.base, href))


def page_links(html: str, base: str) -> list[str]:
    p = _Links(base)
    p.feed(html)
    return p.links


def sitemap_locs(xml: str) -> tuple[list[str], list[str]]:
    """(page URLs, nested sitemap URLs) of one sitemap or sitemap index."""
    locs = LOC.findall(xml)
    if "<sitemapindex" in xml.lower():
        return [], locs
    return locs, []


def robots_sitemaps(robots: str) -> list[str]:
    return [line.split(":", 1)[1].strip() for line in robots.splitlines()
            if line.lower().startswith("sitemap:")]


def keep(url: str, domains: list[str]) -> bool:
    path = urlsplit(url).path.lower()
    return url.startswith("http") and on_domains(url, domains) and not path.endswith(SKIP_EXTENSIONS)


def collect_candidates(seed_url: str, domains: list[str], max_urls: int = 5000,
                       max_sitemaps: int = 30) -> tuple[list[str], dict]:
    """Seed-page links plus sitemap URLs of every official host seen, normalised and deduplicated."""
    t0 = time.time()
    stats = {"seed_status": None, "seed_links": 0, "hosts": [], "sitemaps_read": [],
             "sitemap_urls": 0, "truncated": False}
    found: dict[str, None] = {}

    status, html = fetch(seed_url)
    stats["seed_status"] = status
    links = [u for u in page_links(html, seed_url) if keep(u, domains)] if html else []
    stats["seed_links"] = len(links)
    for u in links:
        found[normalize_url(u)] = None

    hosts = sorted({urlsplit(u).hostname for u in [seed_url, *links] if urlsplit(u).hostname})
    hosts = [h for h in hosts if on_domains("https://" + h, domains)]
    stats["hosts"] = hosts

    queue: list[str] = []
    for h in hosts:
        _, robots = fetch(f"https://{h}/robots.txt")
        queue.extend(robots_sitemaps(robots) or [f"https://{h}/sitemap.xml"])
    seen_maps: set[str] = set()
    while queue and len(seen_maps) < max_sitemaps and len(found) < max_urls:
        sm = queue.pop(0)
        if sm in seen_maps:
            continue
        seen_maps.add(sm)
        status, xml = fetch(sm)
        if status != 200 or not xml:
            continue
        stats["sitemaps_read"].append(sm)
        pages, nested = sitemap_locs(xml)
        queue.extend(n for n in nested if on_domains(n, domains))
        for u in pages:
            if keep(u, domains):
                found.setdefault(normalize_url(u), None)
                stats["sitemap_urls"] += 1
                if len(found) >= max_urls:
                    stats["truncated"] = True
                    break
    stats["candidates"] = len(found)
    stats["seconds"] = round(time.time() - t0, 3)
    return list(found), stats
