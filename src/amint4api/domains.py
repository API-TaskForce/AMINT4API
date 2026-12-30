"""Official domain of an API from its URL."""
from __future__ import annotations

from urllib.parse import urlsplit

import tldextract

# The bundled list of public suffixes: no download, and no cache outside the working folder. Private
# suffixes count, so that `myapi.github.io` is a domain and `github.io` is not.
_EXTRACT = tldextract.TLDExtract(cache_dir=None, suffix_list_urls=(), include_psl_private_domains=True)


def official_domain(url: str) -> str | None:
    """`example.co.uk` for `https://api.example.co.uk/pricing`. None for an IP address, a local name or
    a bare suffix, which are not public domains."""
    host = urlsplit(url).hostname or ""
    return _EXTRACT(host).top_domain_under_public_suffix.lower() or None
