import json

from amint4api.compare import compare


def make_run(tmp, name, urls, tool):
    d = tmp / name
    d.mkdir()
    (d / "run.json").write_text(json.dumps({
        "run_id": name, "git_commit": "abcdef123", "git_dirty": False,
        "settings": {"discovery": {"web_search_tool": tool}},
        "totals": {"web_search_requests": 3, "input_tokens": 1000, "output_tokens": 10,
                   "long_tier_requests": 0, "cost_usd": 0.1, "seconds": 5}}))
    (d / "sourcemap.json").write_text(json.dumps({
        "stats": {"total": len(urls), "by_agent": {}, "not_seen_in_search": 0},
        "sources": [{"url": u, "categories": ["pricing"], "confidence": 0.9} for u in urls]}))
    return d


def test_compare_overlap(tmp_path):
    a = make_run(tmp_path, "a", ["https://x.com/1", "https://x.com/2"], "web_search_20250305")
    b = make_run(tmp_path, "b", ["https://x.com/2", "https://x.com/3"], "web_search_20260209")
    c = compare(a, b)
    assert c["both"] == ["https://x.com/2"]
    assert [u for u, *_ in c["only_a"]] == ["https://x.com/1"]
    assert [u for u, *_ in c["only_b"]] == ["https://x.com/3"]
    assert c["jaccard"] == round(1 / 3, 3)
    assert c["b"]["search_tool"] == "web_search_20260209"


def test_recall(tmp_path, monkeypatch):
    from amint4api import recall as rec
    (tmp_path / "references" / "x").mkdir(parents=True)
    (tmp_path / "references" / "x" / "sources.yaml").write_text(
        "sources:\n- {url: 'https://www.x.com/pricing', tier: A}\n- {url: 'https://docs.x.com/a.html', tier: A}\n"
        "- {url: 'https://x.com/b', tier: B}\n")
    monkeypatch.setattr(rec, "EVALUATION_DIR", tmp_path)
    d = tmp_path / "run"
    d.mkdir()
    (d / "run.json").write_text('{"run_id": "r", "api": "x"}')
    (d / "sourcemap.json").write_text('{"sources": [{"url": "https://x.com/pricing", "found_by": ["core"]},'
                                      '{"url": "https://x.com/other", "found_by": ["crawl"]}]}')
    r = rec.recall(d)
    assert r["recall_A"] == "1/2" and r["recall_essential"] == "1/2"
    assert r["recall_B"] == "0/1" and r["precision"] == 0.5
    assert r["missing_A"] == ["https://docs.x.com/a"]
