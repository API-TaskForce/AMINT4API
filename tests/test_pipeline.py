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


def test_build_pool_joins_runs_and_exploration(tmp_path, monkeypatch):
    runs = []
    for name, urls in [("R1", ["https://x.com/a", "https://x.com/b"]), ("R2", ["https://www.x.com/b.html"])]:
        d = tmp_path / name
        d.mkdir()
        (d / "sourcemap.json").write_text(json.dumps({"sources": [{"url": u} for u in urls]}))
        runs.append(d)
    seen = {}

    def fake_snapshot(sm, slug, date=None, name=None):
        seen["sources"] = sm["sources"]
        out = tmp_path / "snap"
        out.mkdir()
        return out, {"date": "2026-01-01", "stats": {}}

    monkeypatch.setattr(pipeline, "snapshot", fake_snapshot)
    snap, _ = pipeline.build_pool("x", runs, ["https://x.com/c", "https://x.com/a"])
    pool = json.loads((snap / "pool.json").read_text())
    assert [s["url"] for s in seen["sources"]] == ["https://x.com/a", "https://x.com/b", "https://x.com/c"]
    assert pool["sources"][0]["found_by"] == ["R1", "exploration"]
    assert pool["sources"][1]["found_by"] == ["R1", "R2"]
    assert pool["only_exploration"] == 1 and pool["runs"] == ["R1", "R2"]


def test_next_discovery_skips_reused_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "EVALUATION_DIR", tmp_path)
    monkeypatch.setattr(pipeline, "__version__", "9.9.9")
    snap = tmp_path / "snapshots" / "x" / "2026-01-01"
    snap.mkdir(parents=True)
    (snap / "pool.json").write_text(json.dumps({"runs": ["R1", "R2"]}))
    done = tmp_path / "runs" / "9.9.9" / "x" / "R3-run"
    done.mkdir(parents=True)
    (done / "run.json").write_text(json.dumps({"discovery_reused_from": "R1"}))
    (tmp_path / "runs" / "9.9.9" / "x" / "R2").mkdir(parents=True)
    (tmp_path / "runs" / "9.9.9" / "x" / "R2" / "sourcemap.json").write_text("{}")
    assert pipeline.next_discovery("x", snap).name == "R2"


def test_next_discovery_finds_s1_runs_of_an_earlier_version(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "EVALUATION_DIR", tmp_path)
    monkeypatch.setattr(pipeline, "__version__", "9.9.10")
    snap = tmp_path / "snapshots" / "x" / "2026-01-01"
    snap.mkdir(parents=True)
    (snap / "pool.json").write_text(json.dumps({"runs": ["R1", "R2"]}))
    for name in ("R1", "R2"):
        d = tmp_path / "runs" / "9.9.9" / "x" / name
        d.mkdir(parents=True)
        (d / "sourcemap.json").write_text("{}")
    used = tmp_path / "runs" / "9.9.10" / "x" / "R9-run"
    used.mkdir(parents=True)
    (used / "run.json").write_text(json.dumps({"discovery_reused_from": "R1"}))
    found = pipeline.next_discovery("x", snap)
    assert found.name == "R2" and found.parent.parent.name == "9.9.9"


def test_find_run_looks_in_every_version(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "EVALUATION_DIR", tmp_path)
    d = tmp_path / "runs" / "1.0.0" / "x" / "R1-run"
    d.mkdir(parents=True)
    (d / "sourcemap.json").write_text("{}")
    assert pipeline.find_run("x", "R1-run") == d
    import pytest
    with pytest.raises(FileNotFoundError):
        pipeline.find_run("x", "nope")


def test_union_of_s1_passes():
    from amint4api.discovery import union_sourcemaps
    a = {"api": "x", "sources": [{"url": "https://x.com/a"}, {"url": "https://x.com/b/"}], "stats": {}}
    b = {"api": "x", "sources": [{"url": "https://www.x.com/b"}, {"url": "https://x.com/c"}], "stats": {}}
    u = union_sourcemaps([a, b], ["p1", "p2"])
    assert [s["url"] for s in u["sources"]] == ["https://x.com/a", "https://x.com/b/", "https://x.com/c"]
    assert u["stats"] == {"total": 3, "per_pass": [2, 2], "in_every_pass": 1}
