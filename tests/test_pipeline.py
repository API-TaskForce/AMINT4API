import json

from amint4api import pipeline


def test_pool_maps_known_urls_and_adds_missing(tmp_path, monkeypatch):
    snap = tmp_path / "snap"
    snap.mkdir()
    index = {"api": "x", "date": "2026-01-01", "stats": {},
             "pages": [{"id": "S01", "url": "https://x.com/a"}, {"id": "S02", "url": "https://www.x.com/b.html"}]}
    (snap / "index.json").write_text(json.dumps(index))
    monkeypatch.setattr(pipeline, "_page", lambda s, d: {"id": s["id"], "url": s["url"], "approx_tokens": 1})
    sm = {"sources": [{"url": "https://x.com/b"}, {"url": "https://x.com/c"}]}
    ids, added = pipeline.extend_pool(snap, sm, "R1")
    assert ids == {"S02", "S03"} and [a["url"] for a in added] == ["https://x.com/c"]
    new = json.loads((snap / "index.json").read_text())
    assert new["pages"][-1]["added_by_run"] == "R1" and len(new["pages"]) == 3
