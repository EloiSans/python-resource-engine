"""CSRF: refusing writes a browser was tricked into sending with the user's
cookies (see docs/security.md#csrf).

Only applications that authenticate with cookies need it. The engine's own
authentication reads ``Authorization`` and ``X-API-Key`` headers, which a
browser never adds to another site's request, so it is off unless
configured:

```python
CSRFPolicy(trusted_origins=["https://app.example.com"], exempt_paths=["/hooks"])
```

Unsafe methods must come from a trusted origin (``Origin``, or ``Referer``
when a browser leaves ``Origin`` out) and carry the token of the CSRF cookie
in a header (double submit). Requests without cookies pass: nothing in them
can be forged.
"""

from __future__ import annotations

import hmac
import secrets
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from resource_engine.errors import PermissionDenied
from resource_engine.security._validation import check_tokens, fail, freeze
from resource_engine.security.cors import _normalize

SECTION = "csrf"

SAFE_METHODS = ("GET", "HEAD", "OPTIONS", "TRACE")


@dataclass(frozen=True)
class CSRFPolicy:
    """CSRF protection for cookie-authenticated HTTP applications.

    Attributes:
        trusted_origins: Origins whose pages may send writes, besides the
            API's own (``https://app.example.com``).
        cookie_name: Cookie holding the CSRF token (readable by scripts,
            unlike the session cookie). Prefer the ``__Host-`` prefix over
            HTTPS: the cookie then can't be set by a subdomain.
        header_name: Header scripts copy the token into.
        same_site: ``SameSite`` of the cookies the application sets
            (``lax`` or ``strict``; ``none`` needs ``secure``).
        secure: Send the cookies over HTTPS only.
        exempt_paths: Path prefixes not checked, for endpoints that
            authenticate otherwise (signed webhooks). Never the session's own.
        require_token: Also require the double-submit token, not only a
            trusted origin.
    """

    trusted_origins: Sequence[str] = ()
    cookie_name: str = "__Host-csrf"
    header_name: str = "X-CSRF-Token"
    same_site: Literal["lax", "strict", "none"] = "lax"
    secure: bool = True
    exempt_paths: Sequence[str] = ()
    require_token: bool = True

    def __post_init__(self) -> None:
        origins = freeze(self.trusted_origins, "trusted_origins", section=SECTION)
        normalized = []
        for origin in origins:
            value = _normalize(origin)
            if value is None:
                raise fail(f"Origin {origin!r} must be scheme://host[:port]", section=SECTION)
            normalized.append(value)
        object.__setattr__(self, "trusted_origins", tuple(normalized))
        paths = freeze(self.exempt_paths, "exempt_paths", section=SECTION)
        if any(not p.startswith("/") for p in paths):
            raise fail("exempt_paths must start with '/'", section=SECTION)
        object.__setattr__(self, "exempt_paths", paths)
        check_tokens([self.cookie_name, self.header_name], "cookie or header name", section=SECTION)
        if self.same_site not in ("lax", "strict", "none"):
            raise fail("same_site must be lax, strict or none", section=SECTION)
        if self.same_site == "none" and not self.secure:
            raise fail("same_site='none' needs secure=True", section=SECTION)
        if self.cookie_name.startswith("__Host-") and not self.secure:
            raise fail("A __Host- cookie needs secure=True", section=SECTION)

    @staticmethod
    def new_token() -> str:
        """A fresh token for the CSRF cookie (256 random bits)."""
        return secrets.token_urlsafe(32)

    def exempt(self, path: str) -> bool:
        """Whether ``path`` is under an exempt prefix."""
        return any(
            path == p.rstrip("/") or path.startswith(p.rstrip("/") + "/") for p in self.exempt_paths
        )

    def check(
        self,
        *,
        method: str,
        path: str,
        own_origin: str,
        headers: Mapping[str, str],
        cookies: Mapping[str, str],
    ) -> None:
        """Raise ``PermissionDenied`` (RE-E702, ``details.reason="csrf"``)
        for a forged request. ``headers`` have lower-case names;
        ``own_origin`` is the API's public origin."""
        if method.upper() in SAFE_METHODS or not cookies or self.exempt(path):
            return
        origin = headers.get("origin")
        if not origin or origin == "null":
            referer = headers.get("referer")
            origin = _origin_of(referer) if referer else None
        trusted = {o for o in (_normalize(own_origin), *self.trusted_origins) if o}
        sent_origin = _normalize(origin) if origin else None
        if sent_origin is None or sent_origin not in trusted:
            raise _denied("The request's origin is not trusted")
        if self.require_token:
            cookie = cookies.get(self.cookie_name, "")
            sent = headers.get(self.header_name.lower(), "")
            if not cookie or not sent or not hmac.compare_digest(cookie, sent):
                raise _denied(f"Send the {self.cookie_name} cookie's value in {self.header_name}")


def _origin_of(url: str) -> str | None:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}" if parts.scheme and parts.netloc else None


def _denied(message: str) -> PermissionDenied:
    return PermissionDenied(
        message,
        hint="Writes from a browser need a trusted origin and the CSRF token.",
        details={"reason": "csrf"},
        doc=f"docs/security.md#{SECTION}",
    )


__all__ = ["SAFE_METHODS", "CSRFPolicy"]
