"""URL normalisation and the merge of discovery outputs (S1, done in code)."""
from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING_PREFIXES = ("utm_",)
TRACKING_KEYS = {"gclid", "fbclid", "ref", "ref_src", "mc_cid", "mc_eid", "_gl", "hsa_acc"}


def normalize_url(url: str) -> str:
    """Canonical form used to compare URLs.

    Lower-case scheme and host, https, no 'www.', no fragment, no tracking
    parameters, no trailing slash (except the root), sorted query parameters.
    """
    url = url.strip()
    parts = urlsplit(url if "://" in url else "https://" + url)
    host = (parts.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if parts.port and parts.port not in (80, 443):
        host = f"{host}:{parts.port}"
    path = parts.path or "/"
    if len(path) > 1:
        path = path.rstrip("/")
    if path.endswith(".html"):          # /a and /a.html are served as the same page by most sites
        path = path[:-5] or "/"
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith(TRACKING_PREFIXES) and k.lower() not in TRACKING_KEYS
    ]
    return urlunsplit(("https", host, path, urlencode(sorted(query)), ""))


def with_www(url: str) -> str | None:
    """The same URL on www.<host> when the host is a bare two-label name (example.com), else None.

    normalize_url drops "www." to compare URLs, so S1 hands S2 the bare host; some sites serve
    their pages only under www (D21)."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    if host.startswith("www.") or host.count(".") != 1:
        return None
    return urlunsplit(parts._replace(netloc="www." + parts.netloc))


def on_domains(url: str, domains: list[str]) -> bool:
    """True if the URL's host is one of the domains or a subdomain of one."""
    host = urlsplit(normalize_url(url)).hostname or ""
    return any(host == d or host.endswith("." + d) for d in (d.lower().removeprefix("www.") for d in domains))


def merge_sources(outputs: dict[str, dict], searched_urls: dict[str, list[str]], domains: list[str]) -> dict:
    """Merge the outputs of the discovery agents into one source map.

    outputs:        agent -> parsed JSON ({"api_name", "sources": [...]})
    searched_urls:  agent -> URLs returned by the web search tool in that call
    """
    seen_in_search = {normalize_url(u) for urls in searched_urls.values() for u in urls}
    merged: dict[str, dict] = {}
    for agent, out in outputs.items():
        for src in out.get("sources", []):
            key = normalize_url(src["url"])
            entry = merged.setdefault(key, {
                "url": key,
                "original_urls": [],
                "categories": [],
                "found_by": [],
                "reasons": [],
                "confidence": 0.0,
            })
            if src["url"] not in entry["original_urls"]:
                entry["original_urls"].append(src["url"])
            for c in src.get("categories", []):
                if c not in entry["categories"]:
                    entry["categories"].append(c)
            if agent not in entry["found_by"]:
                entry["found_by"].append(agent)
            entry["reasons"].append({"agent": agent, "reason": src.get("reason", "")})
            entry["confidence"] = max(entry["confidence"], float(src.get("confidence", 0)))

    sources = []
    for entry in merged.values():
        entry["seen_in_search"] = entry["url"] in seen_in_search
        entry["on_official_domain"] = on_domains(entry["url"], domains) if domains else None
        sources.append(entry)
    sources.sort(key=lambda e: (-len(e["found_by"]), -e["confidence"], e["url"]))
    for i, entry in enumerate(sources, 1):
        entry["id"] = f"S{i:02d}"

    return {
        "sources": sources,
        "stats": {
            "total": len(sources),
            "by_agent": {a: len(o.get("sources", [])) for a, o in outputs.items()},
            "not_seen_in_search": sum(not s["seen_in_search"] for s in sources),
            "off_domain": sum(s["on_official_domain"] is False for s in sources),
        },
    }
