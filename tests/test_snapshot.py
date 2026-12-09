import gzip
import json

import pytest

from amint4api import snapshot as snap

HTML = """<html><head><script>var x=1</script><style>a{}</style></head><body>
<nav>Menu Pricing Docs</nav>
<main><h1>Rate limits</h1><p>Each plan has a daily quota.</p>
<table><tr><th>Plan</th><th>Requests/day</th></tr><tr><td>Free</td><td>100</td></tr></table>
<div style="display:none">hidden text</div></main>
<footer>Copyright</footer></body></html>"""


def test_clean_html_keeps_tables_and_drops_navigation():
    md = snap.clean_html(HTML)
    assert "# Rate limits" in md
    assert "| Free | 100 |" in md
    assert "Menu" not in md and "Copyright" not in md and "var x" not in md and "hidden text" not in md


def test_snapshot_writes_index_and_never_overwrites(tmp_path, monkeypatch):
    monkeypatch.setattr(snap, "fetch", lambda url, timeout=20.0: (200, HTML) if "ok" in url else (404, ""))
    sm = {"sources": [{"id": "S01", "url": "https://x.com/ok"}, {"id": "S02", "url": "https://x.com/missing"}]}
    out, index = snap.snapshot(sm, "x", date="2026-12-09", base=tmp_path)
    assert index["stats"]["ok"] == 1 and index["stats"]["failed"] == 1
    assert "| Free | 100 |" in (out / "S01.md").read_text()
    assert gzip.decompress((out / "S01.html.gz").read_bytes()).decode() == HTML
    assert json.loads((out / "index.json").read_text())["pages"][0]["sha256"]
    with pytest.raises(FileExistsError):
        snap.snapshot(sm, "x", date="2026-12-09", base=tmp_path)
