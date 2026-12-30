"""Keep an extraction away from private and internal addresses.

The URL comes from a user, and pages, redirects and sitemaps can point anywhere. Checking a URL before
visiting it is not enough: a redirect, a resource of the page or a name that changes its address
would escape. So every connection of the download and of the browser goes through a small proxy in this
process. It resolves the name, drops the addresses that are not public and connects to one of the
addresses it has checked.

It is on inside `protected()`. The commands of the experiment do not use it.
"""
from __future__ import annotations

import contextlib
import ipaddress
import select
import socket
import socketserver
import threading
import urllib.request
from urllib.parse import urlsplit

CONNECT_TIMEOUT_S = 20.0
IDLE_TIMEOUT_S = 120.0
MAX_HEAD = 65_536
NAT64 = ipaddress.ip_network("64:ff9b::/96")


def is_public(address: str) -> bool:
    """False for private, loopback, link-local (cloud metadata), reserved and multicast addresses, also
    when an IPv6 address carries an IPv4 one inside."""
    ip = ipaddress.ip_address(address.split("%", 1)[0])
    if ip.version == 6:
        inside = ip.ipv4_mapped or ip.sixtofour or (ip.teredo and ip.teredo[1])
        if ip in NAT64:
            inside = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
        if inside:
            ip = inside
    return ip.is_global and not ip.is_multicast


class Refused(Exception):
    pass


def _connect(host: str, port: int) -> socket.socket:
    """A connection to a public address of the host. The name is resolved only once."""
    addresses = [a[4][0] for a in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    public = [a for a in dict.fromkeys(addresses) if is_public(a)]
    if not public:
        raise Refused(host)
    error: OSError | None = None
    for address in public:
        try:
            return socket.create_connection((address, port), timeout=CONNECT_TIMEOUT_S)
        except OSError as exc:
            error = exc
    raise error


class _Handler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        self.request.settimeout(IDLE_TIMEOUT_S)
        try:
            head, rest = self._head()
            method, target, version = head[0].split(" ", 2)
            tunnel = method == "CONNECT"
            parts = urlsplit(f"//{target}" if tunnel else target)
            if not parts.hostname or not tunnel and parts.scheme != "http":
                return self._answer("400 Bad Request")
            upstream = _connect(parts.hostname, parts.port or (443 if tunnel else 80))
        except Refused:
            return self._answer("403 Forbidden")
        except (OSError, ValueError, UnicodeError):
            return self._answer("502 Bad Gateway")
        with upstream:
            try:
                if tunnel:
                    self.request.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
                else:                        # one request per connection: the next one is checked again
                    path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
                    kept = [h for h in head[1:] if h.split(":", 1)[0].strip().lower()
                            not in ("connection", "proxy-connection", "keep-alive")]
                    lines = [f"{method} {path} {version}", *kept, "Connection: close"]
                    upstream.sendall(("\r\n".join(lines) + "\r\n\r\n").encode("latin-1"))
                if rest:
                    upstream.sendall(rest)
                self._relay(upstream)
            except OSError:
                pass                         # one of the two ends closed

    def _head(self) -> tuple[list[str], bytes]:
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = self.request.recv(8192)
            if not chunk or len(data) > MAX_HEAD:
                raise ValueError("incomplete request")
            data += chunk
        head, rest = data.split(b"\r\n\r\n", 1)
        return head.decode("latin-1").split("\r\n"), rest

    def _answer(self, status: str) -> None:
        with contextlib.suppress(OSError):
            self.request.sendall(f"HTTP/1.1 {status}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode())

    def _relay(self, upstream: socket.socket) -> None:
        other = {self.request: upstream, upstream: self.request}
        reading = list(other)
        while reading:
            ready, _, _ = select.select(reading, [], [], IDLE_TIMEOUT_S)
            if not ready:
                return
            for sock in ready:
                data = sock.recv(65_536)
                if data:
                    other[sock].sendall(data)
                elif sock is upstream:
                    return
                else:                        # the client has sent everything; the answer may still come
                    reading.remove(sock)
                    upstream.shutdown(socket.SHUT_WR)


class _Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    block_on_close = False
    request_queue_size = 128


class _ThroughProxy(urllib.request.BaseHandler):
    """Every request goes to the proxy. The standard ProxyHandler is not used because it leaves out the
    hosts of `no_proxy` and of the Windows settings, which are usually the internal ones."""
    handler_order = 100

    def __init__(self, address: str):
        self.address = address

    def _open(self, request):
        request.set_proxy(self.address, "http")
        return None                          # the handler of http or https goes on

    http_open = https_open = _open


class SafeProxy:
    def __init__(self):
        self._server = _Server(("127.0.0.1", 0), _Handler)
        self.address = "127.0.0.1:%d" % self._server.server_address[1]
        threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()
        # Only http and https: the default opener of urllib also reads ftp:// and file://.
        self.opener = urllib.request.OpenerDirector()
        for handler in (_ThroughProxy(self.address), urllib.request.HTTPHandler(), urllib.request.HTTPSHandler(),
                        urllib.request.HTTPRedirectHandler(), urllib.request.HTTPDefaultErrorHandler(),
                        urllib.request.HTTPErrorProcessor(), urllib.request.UnknownHandler()):
            self.opener.add_handler(handler)

    def browser_options(self) -> dict:
        """For Chromium, which by default skips the proxy for localhost and in WebRTC."""
        return {"proxy": {"server": f"http://{self.address}", "bypass": "<-loopback>"},
                "args": ["--force-webrtc-ip-handling-policy=disable_non_proxied_udp"]}

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


_lock = threading.Lock()
_proxy: SafeProxy | None = None
_users = 0


def current() -> SafeProxy | None:
    return _proxy


@contextlib.contextmanager
def protected():
    """Every download and every browser started inside goes through the proxy. It is shared by the
    extractions of the process, because its rule is the same for all."""
    global _proxy, _users
    with _lock:
        if _proxy is None:
            _proxy = SafeProxy()
        _users += 1
    try:
        yield _proxy
    finally:
        with _lock:
            _users -= 1
            if _users == 0:
                _proxy.close()
                _proxy = None
