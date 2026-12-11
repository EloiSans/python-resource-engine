"""GuardedTransport: outbound HTTP within an OutboundPolicy (SSRF)."""

from __future__ import annotations

import httpx
import pytest
from resource_engine.errors import RemoteCallFailed
from resource_engine.security import DestinationNotAllowed, OutboundPolicy
from resource_engine_http.outbound import guarded_client


class Upstream:
    """Records what reached the network, and answers."""

    def __init__(self, redirect_to: str | None = None) -> None:
        self.sent: list[httpx.Request] = []
        self.redirect_to = redirect_to

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.sent.append(request)
        if self.redirect_to and len(self.sent) == 1:
            return httpx.Response(302, headers={"Location": self.redirect_to})
        return httpx.Response(200, json={"ok": True})


def dns(table: dict[str, list[str]]):
    async def resolver(host: str, port: int) -> list[str]:
        return table[host]

    return resolver


def client(policy, upstream, table, **options) -> httpx.AsyncClient:
    return guarded_client(
        policy, transport=httpx.MockTransport(upstream), resolver=dns(table), **options
    )


async def test_public_hosts_are_reached_at_the_checked_address():
    upstream = Upstream()
    async with client(OutboundPolicy(), upstream, {"api.example.com": ["93.184.216.34"]}) as c:
        r = await c.get("https://api.example.com/v1/items?x=1")
    assert r.json() == {"ok": True}
    [sent] = upstream.sent
    assert sent.url.host == "93.184.216.34" and sent.url.path == "/v1/items"
    assert sent.headers["host"] == "api.example.com"
    assert sent.extensions["sni_hostname"] == "api.example.com"


@pytest.mark.parametrize(
    "addresses",
    [
        ["127.0.0.1"],
        ["10.0.0.5"],
        ["169.254.169.254"],  # cloud metadata
        ["::ffff:127.0.0.1"],
        ["93.184.216.34", "192.168.1.1"],  # one refused address is enough
    ],
)
async def test_names_resolving_to_refused_addresses(addresses):
    upstream = Upstream()
    async with client(OutboundPolicy(), upstream, {"evil.example": addresses}) as c:
        with pytest.raises(DestinationNotAllowed) as caught:
            await c.get("https://evil.example/")
    assert isinstance(caught.value, RemoteCallFailed)
    assert upstream.sent == []


async def test_urls_refused_before_resolving():
    upstream = Upstream()
    policy = OutboundPolicy(allowed_hosts=["api.example.com"])
    async with client(policy, upstream, {}) as c:
        for url in (
            "http://api.example.com/",  # https only
            "https://other.example/",
            "https://user:pw@api.example.com/",
            "https://169.254.169.254/latest/meta-data",
        ):
            with pytest.raises(DestinationNotAllowed):
                await c.get(url)
    assert upstream.sent == []


async def test_each_redirect_is_checked():
    upstream = Upstream(redirect_to="https://internal.example/admin")
    table = {"api.example.com": ["93.184.216.34"], "internal.example": ["10.1.2.3"]}
    async with client(OutboundPolicy(), upstream, table, follow_redirects=True) as c:
        with pytest.raises(DestinationNotAllowed):
            await c.get("https://api.example.com/")
    assert len(upstream.sent) == 1


async def test_client_settings_come_from_the_policy():
    policy = OutboundPolicy(connect_timeout=2, read_timeout=7, max_redirects=1)
    async with guarded_client(policy) as c:
        assert c.timeout.connect == 2 and c.timeout.read == 7
        assert c.max_redirects == 1
        assert c.trust_env is False


async def test_private_networks_when_allowed():
    upstream = Upstream()
    policy = OutboundPolicy(allowed_networks=["10.0.0.0/8"])
    async with client(policy, upstream, {"svc.internal": ["10.0.0.5"]}) as c:
        assert (await c.get("https://svc.internal/")).status_code == 200


async def test_unresolvable_hosts_are_connect_errors():
    async def broken(host: str, port: int) -> list[str]:
        raise OSError("no such host")

    async with guarded_client(
        OutboundPolicy(), transport=httpx.MockTransport(Upstream()), resolver=broken
    ) as c:
        with pytest.raises(httpx.ConnectError):
            await c.get("https://nowhere.example/")


async def test_a_real_connection_to_the_pinned_address():
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    seen: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            seen.append(self.headers["Host"])
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *_args) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    policy = OutboundPolicy(schemes=("http",), allow_loopback=True)
    try:
        async with guarded_client(policy, resolver=dns({"svc.test": ["127.0.0.1"]})) as c:
            r = await c.get(f"http://svc.test:{port}/")
    finally:
        server.shutdown()
    assert r.text == "ok"
    assert seen == [f"svc.test:{port}"]


async def test_ipv6_addresses_are_pinned_too():
    upstream = Upstream()
    table = {"v6.example": ["2606:2800:220:1:248:1893:25c8:1946"]}
    async with client(OutboundPolicy(), upstream, table) as c:
        await c.get("https://v6.example:8443/x")
    [sent] = upstream.sent
    assert str(sent.url) == "https://[2606:2800:220:1:248:1893:25c8:1946]:8443/x"
    assert sent.headers["host"] == "v6.example:8443"
