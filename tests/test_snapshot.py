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
    out, index = snap.snapshot(sm, "x", date="2026-12-09", base=tmp_path, render=False)
    assert index["stats"]["ok"] == 1 and index["stats"]["failed"] == 1
    assert "| Free | 100 |" in (out / "S01.md").read_text()
    assert gzip.decompress((out / "S01.html.gz").read_bytes()).decode() == HTML
    assert json.loads((out / "index.json").read_text())["pages"][0]["sha256"]
    with pytest.raises(FileExistsError):
        snap.snapshot(sm, "x", date="2026-12-09", base=tmp_path, render=False)


def test_rendered_page_replaces_the_markdown_and_keeps_the_raw(tmp_path):
    from amint4api.snapshot import apply_render
    (tmp_path / "S01.md").write_text("raw template {{price}}", encoding="utf-8")
    entry = {"id": "S01", "url": "u", "status": 200, "md_chars": 21}
    apply_render(entry, "<html><body><main><p>Starter costs 15 a month</p></main></body></html>", 200, tmp_path)
    assert entry["rendered"] and entry["md_chars_raw"] == 21
    assert "15" in (tmp_path / "S01.md").read_text(encoding="utf-8")
    assert (tmp_path / "S01.rendered.html.gz").exists()


def test_a_page_the_plain_get_lost_is_recovered_by_the_browser(tmp_path):
    from amint4api.snapshot import apply_render
    entry = {"id": "S02", "url": "u", "status": 403, "error": "HTTP 403"}
    apply_render(entry, "<html><body><main><p>limit 20 per minute</p></main></body></html>", 200, tmp_path)
    assert "error" not in entry and entry["raw_error"] == "HTTP 403" and entry["status"] == 200
    failed = {"id": "S03", "url": "u", "status": 200, "md_chars": 5}
    apply_render(failed, "", 404, tmp_path)
    assert failed["rendered"] is False and "render_error" in failed


def test_a_run_snapshot_takes_the_next_free_name(tmp_path, monkeypatch):
    monkeypatch.setattr(snap, "fetch", lambda url, timeout=20.0: (200, HTML))
    sm = {"sources": [{"id": "S01", "url": "https://x.com/ok"}]}
    first, _ = snap.snapshot(sm, "x", date="2026-12-09", base=tmp_path, render=False)
    second, _ = snap.snapshot(sm, "x", date="2026-12-09", base=tmp_path, render=False, next_free=True)
    assert first.name == "2026-12-09" and second.name == "2026-12-09-2"


def test_a_bot_check_or_a_poorer_render_keeps_the_raw_markdown(tmp_path):
    from amint4api.snapshot import apply_render
    (tmp_path / "S01.md").write_text("x" * 3000, encoding="utf-8")
    bot = {"id": "S01", "url": "u", "status": 200, "md_chars": 3000}
    apply_render(bot, "<html><head><title>Just a moment...</title></head><body>Performing security "
                      "verification</body></html>", 403 if False else 200, tmp_path)
    assert bot["rendered"] is False and bot["render_error"] == "bot check"
    assert (tmp_path / "S01.md").read_text(encoding="utf-8") == "x" * 3000
    thin = {"id": "S01", "url": "u", "status": 200, "md_chars": 3000}
    apply_render(thin, "<html><body><main><p>Loading</p></main></body></html>", 200, tmp_path)
    assert thin["rendered"] is False and "shorter" in thin["render_error"]


def test_a_captcha_script_in_the_head_is_not_a_bot_check(tmp_path):
    from amint4api.snapshot import apply_render
    (tmp_path / "S01.md").write_text("x" * 40, encoding="utf-8")
    entry = {"id": "S01", "url": "u", "status": 200, "md_chars": 40}
    apply_render(entry, '<html><head><title>Pricing</title><script src="https://www.google.com/recaptcha/api.js">'
                        '</script></head><body><main><p>Starter costs 15 a month, Free costs 0</p></main></body></html>',
                 200, tmp_path)
    assert entry["rendered"] is True


def test_cookie_banners_are_not_content():
    from amint4api.snapshot import clean_html
    html = ('<html><body><div class="cky-consent-container"><p>We use cookies. Accept All</p></div>'
            '<main><p>Plans start at 15 a month. Our cookie policy is linked below.</p></main></body></html>')
    md = clean_html(html)
    assert "Accept All" not in md and "15 a month" in md and "cookie policy" in md


def test_a_header_inside_the_content_is_kept():
    from amint4api.snapshot import clean_html
    html = ('<html><body><header>Site menu</header><main><header><h1>Add a key</h1>'
            '<p>This endpoint is rate-limited to 5 requests per minute.</p></header><p>Body</p></main>'
            '<footer>Site footer</footer></body></html>')
    md = clean_html(html)
    assert "Add a key" in md and "5 requests per minute" in md
    assert "Site menu" not in md and "Site footer" not in md


def test_a_bare_host_that_fails_is_fetched_again_with_www(tmp_path, monkeypatch):
    def fake(url, timeout=20.0):
        return (200, HTML) if url.startswith("https://www.x.com/") else (404, "")
    monkeypatch.setattr(snap, "fetch", fake)
    sm = {"sources": [{"id": "S01", "url": "https://x.com/ok"}, {"id": "S02", "url": "https://docs.x.com/ok"}]}
    out, index = snap.snapshot(sm, "x", date="2026-12-14", base=tmp_path, render=False)
    first, second = index["pages"]
    assert first["status"] == 200 and first["url"] == "https://x.com/ok"
    assert first["fetched_url"] == "https://www.x.com/ok"
    assert "error" in second and "fetched_url" not in second      # subdomains are not changed


def test_a_form_that_wraps_the_page_keeps_its_content():
    html = """<html><body><form id="aspnetForm"><nav>Menu</nav><main><h1>Pricing</h1>
    <p>500 requests per day</p><form><input name="q"><button>Search</button></form></main></form></body></html>"""
    md = snap.clean_html(html)
    assert "500 requests per day" in md and "# Pricing" in md
    assert "Menu" not in md and "Search" not in md          # nav and the inner search form still go


def test_a_form_that_holds_most_of_the_page_keeps_its_content():
    html = """<html><body><form id="aspnetForm"><div><h1>Plans</h1><p>Free 500 requests per day.
    Pro from $1 per month with more requests per day.</p></div></form><p>x</p></body></html>"""
    md = snap.clean_html(html)
    assert "500 requests per day" in md and "# Plans" in md


def test_markup_inside_a_template_is_not_content():
    html = """<html><body><template><main><p>Menu item</p></main></template>
    <main><h1>Pricing</h1><p>Starter 1,000 searches per month</p></main></body></html>"""
    md = snap.clean_html(html)
    assert "Starter 1,000 searches" in md and "Menu item" not in md


def test_an_inlined_frame_is_content():
    html = """<html><body><main><h1>Pricing</h1><x-table></x-table>
    <div data-amint-frame=""><p>Standard 29 EUR per month</p></div></main></body></html>"""
    assert "Standard 29 EUR per month" in snap.clean_html(html)
