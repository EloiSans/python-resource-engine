"""Outbound requests: which destinations the application's own HTTP calls
may reach (SSRF; see docs/security.md#ssrf).

```python
policy = OutboundPolicy(allowed_hosts=["*.example.com"])
policy.check_url("https://api.example.com/v1")   # scheme and host, before resolving
policy.check_address("api.example.com", ip)       # every resolved address, at connect
```

The policy decides; an HTTP client adapter (``resource-engine-http``)
applies it when it connects, to the address it actually connects to, and
again after each redirect. Checking a name before resolving it isn't enough:
DNS can answer differently a moment later (rebinding).
"""

from __future__ import annotations

import ipaddress
from collections.abc import Sequence
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from resource_engine.errors import RemoteCallFailed
from resource_engine.security._validation import check_positive, fail, freeze

SECTION = "ssrf"

type IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
type IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network

#: Cloud metadata services: credentials of the machine. Refused even when
#: private addresses are allowed, unless listed in ``allowed_networks``.
METADATA_NETWORKS: tuple[str, ...] = (
    "169.254.169.254/32",  # AWS, GCP, Azure, OpenStack...
    "169.254.170.2/32",  # AWS ECS task credentials
    "100.100.100.200/32",  # Alibaba Cloud
    "fd00:ec2::254/128",  # AWS over IPv6
)


class DestinationNotAllowed(RemoteCallFailed):
    """An outbound call to a destination the ``OutboundPolicy`` refuses
    (RE-E501). ``details.reason`` says why; the address is not echoed back."""


@dataclass(frozen=True)
class OutboundPolicy:
    """Destinations outbound HTTP calls may reach.

    Attributes:
        allowed_hosts: When given, only these host names (``api.example.com``;
            ``*.example.com`` for its subdomains, not itself).
        allowed_networks: Networks allowed even when private, loopback or
            metadata (``10.20.0.0/16`` for an internal service). Prefer the
            narrowest network.
        allow_private: Allow private, shared and unique-local addresses
            (``10/8``, ``192.168/16``, ``fc00::/7``...).
        allow_loopback: Allow ``127/8`` and ``::1``.
        schemes: URL schemes allowed.
        blocked_networks: Always refused, whatever else allows them.
        connect_timeout: Seconds to connect.
        read_timeout: Seconds to wait for data.
        max_redirects: Redirects followed, each one checked again.
    """

    allowed_hosts: Sequence[str] = ()
    allowed_networks: Sequence[str] = ()
    allow_private: bool = False
    allow_loopback: bool = False
    schemes: Sequence[str] = ("https",)
    blocked_networks: Sequence[str] = ()
    connect_timeout: float = 5.0
    read_timeout: float = 30.0
    max_redirects: int = 3
    _allowed: tuple[IPNetwork, ...] = field(default=(), init=False, repr=False, compare=False)
    _blocked: tuple[IPNetwork, ...] = field(default=(), init=False, repr=False, compare=False)
    _metadata: tuple[IPNetwork, ...] = field(default=(), init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        hosts = tuple(
            h.lower().rstrip(".")
            for h in freeze(self.allowed_hosts, "allowed_hosts", section=SECTION)
        )
        for host in hosts:
            if not host or "*" in host.removeprefix("*."):
                raise fail(f"allowed_hosts: {host!r} is not a host or *.domain", section=SECTION)
        object.__setattr__(self, "allowed_hosts", hosts)
        object.__setattr__(
            self,
            "schemes",
            tuple(s.lower() for s in freeze(self.schemes, "schemes", section=SECTION)),
        )
        if not self.schemes or any(s not in {"http", "https"} for s in self.schemes):
            raise fail("schemes may only be http and https", section=SECTION)
        object.__setattr__(self, "_allowed", _networks(self.allowed_networks, "allowed_networks"))
        object.__setattr__(self, "_blocked", _networks(self.blocked_networks, "blocked_networks"))
        object.__setattr__(self, "_metadata", _networks(METADATA_NETWORKS, "metadata"))
        check_positive(self.connect_timeout, "connect_timeout", section=SECTION)
        check_positive(self.read_timeout, "read_timeout", section=SECTION)
        if self.max_redirects < 0:
            raise fail("max_redirects can't be negative", section=SECTION)

    def check_url(self, url: str) -> tuple[str, int]:
        """The host and port of ``url``; raises ``DestinationNotAllowed`` for
        a scheme or host the policy refuses. A literal address is checked
        too; names are checked again once resolved (``check_address``)."""
        try:
            parts = urlsplit(url)
            port = parts.port
        except ValueError:
            raise _refused("invalid URL") from None
        scheme = parts.scheme.lower()
        if scheme not in self.schemes:
            raise _refused(f"scheme {scheme or '(none)'!r} not allowed")
        host = (parts.hostname or "").rstrip(".")
        if not host:
            raise _refused("no host")
        if parts.username or parts.password:
            raise _refused("credentials in the URL")
        if not self.host_allowed(host):
            raise _refused("host not allowed")
        literal = _literal(host)
        if literal is not None:
            self.check_address(host, literal)
        return host, port or (443 if scheme == "https" else 80)

    def host_allowed(self, host: str) -> bool:
        """Whether ``allowed_hosts`` (when given) lets ``host`` in."""
        if not self.allowed_hosts:
            return True
        host = host.lower().rstrip(".")
        for allowed in self.allowed_hosts:
            if allowed.startswith("*."):
                if host.endswith(allowed[1:]):
                    return True
            elif host == allowed:
                return True
        return False

    def address_allowed(self, address: IPAddress | str) -> bool:
        """Whether an outbound connection may go to ``address``."""
        ip = ipaddress.ip_address(address) if isinstance(address, str) else address
        ip = _unmapped(ip)
        if any(ip in net for net in self._blocked):
            return False
        if any(ip in net for net in self._allowed):
            return True
        if any(ip in net for net in self._metadata):
            return False
        if ip.is_loopback:
            return self.allow_loopback
        if ip.is_unspecified or ip.is_multicast or ip.is_link_local or ip.is_reserved:
            return False
        if ip.is_private or (isinstance(ip, ipaddress.IPv4Address) and ip in _SHARED):
            return self.allow_private
        return ip.is_global

    def check_address(self, host: str, address: IPAddress | str) -> None:
        """Raise ``DestinationNotAllowed`` when ``host`` resolved to an address
        the policy refuses. Call it for the address actually connected to."""
        try:
            allowed = self.address_allowed(address)
        except ValueError:
            raise _refused("invalid address") from None
        if not allowed:
            raise _refused(f"{host!r} resolves to a refused address")


_SHARED = ipaddress.ip_network("100.64.0.0/10")  # carrier-grade NAT
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


def _unmapped(ip: IPAddress) -> IPAddress:
    """The IPv4 address an IPv6 one stands for (IPv4-mapped, 6to4, Teredo,
    NAT64): ``::ffff:127.0.0.1`` is loopback."""
    if not isinstance(ip, ipaddress.IPv6Address):
        return ip
    if ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    if ip.sixtofour is not None:  # 2002::/16 carries an IPv4 address
        return ip.sixtofour
    if ip.teredo is not None:  # 2001::/32: (server, client)
        return ip.teredo[1]
    if ip in _NAT64:  # 64:ff9b::/96 translates to the last 32 bits
        return ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
    return ip


def _literal(host: str) -> IPAddress | None:
    try:
        return ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return None


def _networks(values: Sequence[str], name: str) -> tuple[IPNetwork, ...]:
    out = []
    for value in freeze(values, name, section=SECTION):
        try:
            out.append(ipaddress.ip_network(value, strict=False))
        except ValueError as exc:
            raise fail(f"{name}: {value!r} is not a network", section=SECTION) from exc
    return tuple(out)


def _refused(reason: str) -> DestinationNotAllowed:
    error = DestinationNotAllowed(
        f"Outbound request refused: {reason}",
        service="outbound",
        operation="connect",
        hint="Allow the destination in the OutboundPolicy if it is trusted.",
        doc=f"docs/security.md#{SECTION}",
    )
    error.details["reason"] = reason
    return error


__all__ = ["METADATA_NETWORKS", "DestinationNotAllowed", "OutboundPolicy"]
