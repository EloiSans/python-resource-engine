"""Outbound HTTP within an ``OutboundPolicy`` (SSRF protection; see
docs/security.md#ssrf).

```python
from resource_engine.security import OutboundPolicy
from resource_engine_http import guarded_client

client = guarded_client(OutboundPolicy(allowed_hosts=["api.partner.example"]))
RestRepository(client, ...)            # any adapter that takes an httpx client
```

Every request, redirects included, goes through ``GuardedTransport``:

1. The URL's scheme and host must be allowed (``check_url``).
2. The host is resolved here and every address it resolves to must be
   allowed: one refused address refuses the request.
3. The connection goes to the address that was checked, not to a second
   lookup, so a DNS answer that changes in between (DNS rebinding) can't
   send it elsewhere. TLS still checks the certificate against the host
   name.

A refusal raises ``DestinationNotAllowed`` (a ``RemoteCallFailed``, 502)
before anything is sent.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
from resource_engine.security import DestinationNotAllowed, OutboundPolicy

Resolver = Callable[[str, int], Awaitable[list[str]]]


async def resolve(host: str, port: int) -> list[str]:
    """Every address ``host`` resolves to (the system resolver)."""
    loop = asyncio.get_running_loop()
    infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


class GuardedTransport(httpx.AsyncBaseTransport):
    """An httpx transport that only connects where ``policy`` allows.

    Args:
        policy: The destinations allowed.
        transport: The transport that sends the checked request (default
            ``httpx.AsyncHTTPTransport()``).
        resolver: ``(host, port) -> [addresses]`` (default: the system's).
    """

    def __init__(
        self,
        policy: OutboundPolicy,
        transport: httpx.AsyncBaseTransport | None = None,
        *,
        resolver: Resolver = resolve,
    ) -> None:
        self.policy = policy
        self.transport = transport or httpx.AsyncHTTPTransport()
        self.resolver = resolver

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        """Check the destination, then send ``request`` to the checked address."""
        host, port = self.policy.check_url(str(request.url))
        literal = _literal(host)
        if literal is not None:
            address = str(literal)
        else:
            try:
                addresses = await self.resolver(host, port)
            except OSError as exc:
                raise httpx.ConnectError(f"Can't resolve {host!r}: {exc}", request=request) from exc
            if not addresses:
                raise httpx.ConnectError(f"{host!r} has no address", request=request)
            for candidate in addresses:
                self.policy.check_address(host, candidate)
            address = addresses[0]
        pinned = httpx.Request(
            request.method,
            request.url.copy_with(host=address),
            headers=request.headers,  # Host keeps the name
            stream=request.stream,
            extensions={**request.extensions, "sni_hostname": host},
        )
        return await self.transport.handle_async_request(pinned)

    async def aclose(self) -> None:
        """Close the inner transport."""
        await self.transport.aclose()


def guarded_client(
    policy: OutboundPolicy,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    resolver: Resolver = resolve,
    **options: Any,
) -> httpx.AsyncClient:
    """An ``httpx.AsyncClient`` whose requests stay within ``policy``, with
    its timeouts and redirect limit. ``options`` go to the client
    (``base_url``, ``headers``, ``follow_redirects``...). Proxies from the
    environment are off: a proxy would resolve names where they can't be
    checked."""
    options.setdefault(
        "timeout", httpx.Timeout(policy.read_timeout, connect=policy.connect_timeout)
    )
    options.setdefault("max_redirects", policy.max_redirects)
    options.setdefault("trust_env", False)
    return httpx.AsyncClient(
        transport=GuardedTransport(policy, transport, resolver=resolver), **options
    )


def _literal(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return None


__all__ = ["DestinationNotAllowed", "GuardedTransport", "guarded_client", "resolve"]
