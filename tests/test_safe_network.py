"""An extraction never reaches a private address (T011). Everything runs on this computer.

127.0.0.1 plays the public Internet and 127.0.0.2 the internal network.
"""
import http.server
import os
import socket
import threading
import urllib.request

import pytest

from amint4api import crawl, safe_network, snapshot

PUBLIC, INTERNAL = "127.0.0.1", "127.0.0.2"


@pytest.mark.parametrize("address,public", [
    ("8.8.8.8", True), ("2606:4700:4700::1111", True), ("::ffff:8.8.8.8", True), ("64:ff9b::808:808", True),
    ("127.0.0.1", False), ("0.0.0.0", False), ("10.1.2.3", False), ("172.16.0.1", False), ("192.168.1.1", False),
    ("169.254.169.254", False), ("100.64.0.1", False), ("224.0.0.1", False), ("255.255.255.255", False),
    ("::1", False), ("::", False), ("fe80::1%eth0", False), ("fd00::1", False), ("ff02::1", False),
    ("::ffff:127.0.0.1", False), ("::ffff:10.0.0.1", False), ("64:ff9b::7f00:1", False), ("2002:7f00:1::", False),
])
def test_public_addresses(address, public):
    assert safe_network.is_public(address) is public


class Site(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, ip, pages):
        self.pages, self.seen = pages, []
        super().__init__((ip, 0), _Handler)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    @property
    def port(self):
        return self.server_address[1]


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.seen.append(self.path)
        status, headers, body = self.server.pages.get(self.path, (404, {}, "missing"))
        self.send_response(status)
        for k, v in {"Content-Type": "text/html", "Content-Length": str(len(body)), **headers}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *args):
        pass


@pytest.fixture(autouse=True)
def no_proxy_of_this_computer(monkeypatch):
    for name in ("http_proxy", "https_proxy", "all_proxy", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.upper(), raising=False)
    monkeypatch.setattr(urllib.request, "_opener", None)   # built once, with the proxies of that moment


@pytest.fixture
def world(monkeypatch):
    """Two sites, names for them, and the rule that only 127.0.0.1 is public."""
    internal = Site(INTERNAL, {"/secret": (200, {}, "<p>secret</p>")})
    public = Site(PUBLIC, {})
    inside, outside = f"http://internal.test:{internal.port}/secret", f"http://public.test:{public.port}"
    number = f"http://{INTERNAL}:{internal.port}/secret"
    public.pages.update({
        "/ok?a=1": (200, {}, "<p>hello</p>"),
        "/redirect": (302, {"Location": inside}, ""),
        "/numeric": (302, {"Location": number}, ""),
        "/hop": (302, {"Location": "/ok?a=1"}, ""),
        "/ftp": (302, {"Location": f"ftp://{INTERNAL}/secret"}, ""),
        "/robots.txt": (200, {}, f"Sitemap: {inside}\nSitemap: file:///etc/hosts\nSitemap: {outside}/map.xml"),
        "/page": (200, {}, f"<main>visible<img src='{number}?img'><iframe src='{number}?frame'></iframe>"
                           f"<script>fetch('{number}?fetch').catch(() => 0)</script><img src='{inside}?name'>"
                           f"<script src='http://localhost:{internal.port}/secret?local'></script></main>"),
    })
    names = {"public.test": PUBLIC, "internal.test": INTERNAL, "localhost": INTERNAL}
    real = socket.getaddrinfo

    def getaddrinfo(host, port, *args, **kwargs):
        return real(names.get(host, host), port, *args, **kwargs)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    monkeypatch.setattr(safe_network, "is_public", lambda address: address == PUBLIC)
    yield type("World", (), {"internal": internal, "public": public, "inside": inside, "outside": outside, "names": names})
    for site in (internal, public):
        site.shutdown()
        site.server_close()


# ---------------------------------------------------------------- download

def test_public_pages_are_read(world):
    with safe_network.protected():
        assert crawl.fetch(world.outside + "/ok?a=1") == (200, "<p>hello</p>")
        assert crawl.fetch(world.outside + "/hop") == (200, "<p>hello</p>")
        assert crawl.fetch(world.outside + "/none")[0] == 404


@pytest.mark.parametrize("path", ["/redirect", "/numeric", "/ftp"])
def test_a_redirect_to_a_private_address(world, path):
    assert crawl.fetch(world.outside + "/redirect") == (200, "<p>secret</p>")      # without protection
    world.internal.seen.clear()
    with safe_network.protected():
        status, text = crawl.fetch(world.outside + path)
    assert status != 200 and text == "" and world.internal.seen == []


def test_a_private_address_given_directly(world, monkeypatch):
    monkeypatch.setenv("no_proxy", "*")                    # internal hosts are usually here
    with safe_network.protected():
        for url in (world.inside, f"http://{INTERNAL}:{world.internal.port}/secret", world.inside.replace("http:", "https:")):
            assert crawl.fetch(url)[0] != 200
    assert world.internal.seen == []


def test_local_files_are_not_read(tmp_path):
    f = tmp_path / "x.txt"
    f.write_text("local")
    assert crawl.fetch(f.as_uri())[1] == "local"           # what urllib does alone
    with safe_network.protected():
        assert crawl.fetch(f.as_uri()) == (0, "")


def test_the_sitemaps_of_robots(world, monkeypatch):
    asked = []
    real = crawl.fetch
    monkeypatch.setattr(crawl, "fetch", lambda url: asked.append(url) or real(url.replace("https://public.test/", world.outside + "/")))
    with safe_network.protected():
        crawl.collect_candidates(world.outside + "/ok?a=1", ["public.test"])
    assert world.inside in asked and "/map.xml" in world.public.seen and world.internal.seen == []


def test_a_name_that_changes_its_address(world, monkeypatch):
    """The name is public when it is checked and private a moment later."""
    answers = [PUBLIC, INTERNAL, INTERNAL]
    real = socket.getaddrinfo
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, *a, **k:
                        real(answers.pop(0) if host == "rebind.test" else host, port, *a, **k))
    with safe_network.protected():
        assert crawl.fetch(f"http://rebind.test:{world.public.port}/ok?a=1")[0] == 200
        assert crawl.fetch(f"http://rebind.test:{world.internal.port}/secret")[0] == 403
    assert world.internal.seen == []


def test_a_name_with_public_and_private_addresses(world, monkeypatch):
    real = socket.getaddrinfo
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, *a, **k:
                        real(INTERNAL, port, *a, **k) + real(PUBLIC, port, *a, **k) if host == "both.test" else real(host, port, *a, **k))
    with safe_network.protected():
        assert crawl.fetch(f"http://both.test:{world.public.port}/ok?a=1")[0] == 200


def test_tunnels(world):
    """https uses CONNECT: the proxy opens the way to a public address only."""
    def connect(target):
        with socket.create_connection((proxy.address.split(":")[0], int(proxy.address.split(":")[1])), 5) as s:
            s.sendall(f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n\r\n".encode())
            answer = s.recv(1000)
            if b" 200 " in answer:
                s.sendall(b"GET /ok?a=1 HTTP/1.0\r\n\r\n")
                while chunk := s.recv(1000):
                    answer += chunk
            return answer
    with safe_network.protected() as proxy:
        assert connect(f"public.test:{world.public.port}").endswith(b"<p>hello</p>")
        assert b" 403 " in connect(f"internal.test:{world.internal.port}")
        assert b" 502 " in connect("nobody.invalid:443") and b" 502 " in connect("bad:port")
    assert world.internal.seen == []


def test_the_proxy_is_shared_and_closed():
    assert safe_network.current() is None
    with safe_network.protected() as a:
        with safe_network.protected() as b:
            assert a is b
        assert safe_network.current() is a
    assert safe_network.current() is None
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", int(a.address.split(":")[1])), 1).close()


# ---------------------------------------------------------------- browser

@pytest.fixture
def chromium():
    from playwright.sync_api import Error, sync_playwright
    try:
        with sync_playwright() as pw:
            pw.chromium.launch().close()
    except Error:
        if os.environ.get("REQUIRE_BROWSER"):
            raise
        pytest.skip("Chromium is not installed")


@pytest.mark.browser
def test_the_browser(world, chromium, tmp_path):
    """Images, frames, scripts and requests of a page, and a redirect of the page itself."""
    by_number = f"http://{PUBLIC}:{world.public.port}"     # Chromium does not know the names of the test
    snapshot.render_pages([{"id": "S01", "url": by_number + "/page"}, {"id": "S02", "url": by_number + "/numeric"}], tmp_path)
    assert {"/secret?img", "/secret?frame", "/secret?fetch", "/secret"} <= set(world.internal.seen)   # unprotected
    world.internal.seen.clear()
    pages = [{"id": "S01", "url": world.outside + "/page"}, {"id": "S02", "url": by_number + "/numeric"},
             {"id": "S03", "url": world.outside + "/redirect"}]
    with safe_network.protected():
        snapshot.render_pages(pages, tmp_path)
    assert pages[0]["rendered"] and "visible" in (tmp_path / "S01.md").read_text(encoding="utf-8")
    assert not pages[1]["rendered"] and not pages[2]["rendered"] and world.internal.seen == []
