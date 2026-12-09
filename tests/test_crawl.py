from types import SimpleNamespace as NS

from amint4api import crawl, discovery
from amint4api.config import Settings

SEED = "https://www.example.com/pricing"
HTML = """<a href="/help/limits">Limits</a> <a href="https://docs.example.com/api">API</a>
<a href="https://other.com/x">x</a> <a href="mailto:a@b.c">m</a> <a href="/logo.png">l</a>"""
ROBOTS = "User-agent: *\nSitemap: https://www.example.com/sitemap_index.xml\n"
INDEX = "<sitemapindex><sitemap><loc>https://www.example.com/sm1.xml</loc></sitemap></sitemapindex>"
SM1 = "<urlset><url><loc>https://www.example.com/help/plans</loc></url><url><loc>https://www.example.com/blog/a</loc></url></urlset>"
DOCS_SM = "<urlset><url><loc>https://docs.example.com/api/send</loc></url></urlset>"

PAGES = {SEED: HTML, "https://www.example.com/robots.txt": ROBOTS,
         "https://www.example.com/sitemap_index.xml": INDEX, "https://www.example.com/sm1.xml": SM1,
         "https://docs.example.com/robots.txt": "", "https://docs.example.com/sitemap.xml": DOCS_SM}


def fake_fetch(url, timeout=20.0):
    return (200, PAGES[url]) if url in PAGES else (404, "")


def test_collect_candidates(monkeypatch):
    monkeypatch.setattr(crawl, "fetch", fake_fetch)
    urls, stats = crawl.collect_candidates(SEED, ["example.com"])
    assert set(urls) == {"https://example.com/help/limits", "https://docs.example.com/api",
                         "https://example.com/help/plans", "https://example.com/blog/a",
                         "https://docs.example.com/api/send"}
    assert stats["seed_links"] == 2           # other.com, mailto and .png are dropped
    assert stats["hosts"] == ["docs.example.com", "www.example.com"]
    assert "https://www.example.com/sm1.xml" in stats["sitemaps_read"]


def test_crawl_agent_keeps_only_listed_urls(monkeypatch):
    monkeypatch.setattr(discovery, "collect_candidates",
                        lambda seed, domains, max_urls: (["https://example.com/help/plans"], {"candidates": 1}))
    answer = ('{"api_name": "X", "sources": ['
              '{"url": "https://example.com/help/plans", "categories": ["pricing"], "reason": "r", "confidence": 0.9},'
              '{"url": "https://example.com/invented", "categories": ["pricing"], "reason": "r", "confidence": 0.5}]}')
    rec = NS(as_dict=lambda: {})
    llm = NS(call=lambda *a, **k: NS(text=answer, record=rec))
    run = NS(add_call=lambda r: None)
    out = discovery.run_crawl_agent({"name": "X", "seed_url": SEED, "domains": ["example.com"]},
                                    Settings(), llm, run)
    assert [s["url"] for s in out["parsed"]["sources"]] == ["https://example.com/help/plans"]
    assert any("not in the candidate list" in e for e in out["errors"])


def test_discover_with_crawl_writes_stage(monkeypatch, tmp_path):
    """Regression: the crawl stats contain 'seconds', which clashed with Run.stage()."""
    from amint4api.runlog import Run
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(discovery, "LLMClient", lambda s: None)
    empty = {"agent": "x", "parsed": {"api_name": "X", "sources": []}, "errors": [], "searched_urls": []}
    monkeypatch.setattr(discovery, "run_agent", lambda a, api, s, llm, run: dict(empty, agent=a))
    monkeypatch.setattr(discovery, "run_crawl_agent", lambda api, s, llm, run: dict(
        empty, agent="crawl", crawl={"seconds": 1.0, "seconds_total": 2.0, "candidates": 3, "sitemaps_read": []}))
    settings = Settings()
    settings.discovery.crawl = True
    run = Run("x", settings, runs_dir=tmp_path)
    discovery.discover({"slug": "x", "name": "X", "seed_url": SEED, "domains": ["example.com"]}, settings, run)
    assert run.stages["S1_crawl"]["seconds"] == 2.0
    assert run.stages["S1_crawl"]["candidates"] == 3
