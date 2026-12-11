"""HTTP security headers: what every HTTP answer carries, decided here and
added by the HTTP adapter (see docs/security.md#http-security-headers).

```python
SecurityHeaders()                                  # the defaults below
SecurityHeaders(hsts=HSTS(), frame_options=None)   # behind HTTPS, framing by CSP only
SecurityHeaders(content_security_policy_by_path={"/docs": SWAGGER_UI_CSP})
```

The headers describe answers; they never replace a header the application
or a route already set (a resource's ``Cached(control=...)``, the explorer's
own policy).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from resource_engine.security._validation import (
    check_tokens,
    check_value,
    fail,
    frozen_map,
)

SECTION = "http-security-headers"

#: A JSON API's policy: it loads nothing, runs nothing and can't be framed.
API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"

#: For Swagger UI and ReDoc as FastAPI serves them: their scripts and styles
#: come from jsDelivr and the page runs one inline script.
SWAGGER_UI_CSP = (
    "default-src 'none'; "
    "script-src 'self' https://cdn.jsdelivr.net 'unsafe-inline'; "
    "style-src 'self' https://cdn.jsdelivr.net https://fonts.googleapis.com 'unsafe-inline'; "
    "img-src 'self' data: https://fastapi.tiangolo.com https://cdn.redoc.ly; "
    "font-src 'self' https://fonts.gstatic.com; "
    "connect-src 'self'; worker-src 'self' blob:; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
)

#: Browser features an API never needs.
DEFAULT_PERMISSIONS_POLICY = (
    "accelerometer=(), camera=(), geolocation=(), gyroscope=(), magnetometer=(), "
    "microphone=(), payment=(), usb=()"
)

_FRAME_OPTIONS = {"DENY", "SAMEORIGIN"}
_REFERRER_POLICIES = {
    "no-referrer",
    "no-referrer-when-downgrade",
    "origin",
    "origin-when-cross-origin",
    "same-origin",
    "strict-origin",
    "strict-origin-when-cross-origin",
    "unsafe-url",
}


@dataclass(frozen=True)
class HSTS:
    """``Strict-Transport-Security``: browsers only reach the site over HTTPS.

    Only send it when every host it covers serves HTTPS, for good: browsers
    refuse plain HTTP to them until ``max_age`` runs out, and a preloaded
    domain stays HTTPS-only in browsers for months after it is withdrawn.
    The HTTP adapter adds it to HTTPS answers only.

    Attributes:
        max_age: Seconds browsers remember it (default one year).
        include_subdomains: Cover every subdomain too.
        preload: Ask to be put in browsers' preload lists; needs
            ``include_subdomains`` and a ``max_age`` of a year or more.
    """

    max_age: int = 31_536_000
    include_subdomains: bool = True
    preload: bool = False

    def __post_init__(self) -> None:
        if self.max_age < 0:
            raise fail("HSTS max_age can't be negative", section=SECTION)
        if self.preload and (not self.include_subdomains or self.max_age < 31_536_000):
            raise fail(
                "HSTS preload needs include_subdomains=True and max_age >= 31536000",
                section=SECTION,
            )

    def value(self) -> str:
        """The header's value."""
        parts = [f"max-age={self.max_age}"]
        if self.include_subdomains:
            parts.append("includeSubDomains")
        if self.preload:
            parts.append("preload")
        return "; ".join(parts)


@dataclass(frozen=True)
class SecurityHeaders:
    """Security headers of HTTP answers, errors included. ``None`` leaves a
    header out.

    Attributes:
        content_type_options: ``X-Content-Type-Options: nosniff``: browsers
            trust the declared ``Content-Type`` instead of guessing one (a
            JSON answer can't be run as a script).
        frame_options: ``X-Frame-Options`` (``DENY`` or ``SAMEORIGIN``), for
            browsers that ignore the CSP's ``frame-ancestors`` (clickjacking).
        referrer_policy: ``Referrer-Policy``. ``no-referrer`` keeps URLs, and
            any ids or tokens in them, out of other sites' logs.
        content_security_policy: ``Content-Security-Policy`` of every answer
            (default ``API_CSP``: nothing may load, run or frame it).
        content_security_policy_by_path: Another policy under a path prefix
            (the longest prefix wins), for pages: ``{"/docs": SWAGGER_UI_CSP}``.
            ``None`` as a value leaves the header out under that prefix.
        permissions_policy: ``Permissions-Policy``: browser features
            (camera, location...) the pages may not use.
        cache_control: ``Cache-Control`` of answers that don't set their own
            (default ``no-store``: errors and writes aren't stored by shared
            caches). Answers a route declares cacheable keep their value,
            so public resources stay cacheable.
        hsts: ``Strict-Transport-Security`` on HTTPS answers; off unless
            given, because it can lock a host out of plain HTTP (see ``HSTS``).
        custom: Further headers, sent as given (``{"Cross-Origin-Opener-Policy":
            "same-origin"}``).
    """

    content_type_options: bool = True
    frame_options: str | None = "DENY"
    referrer_policy: str | None = "no-referrer"
    content_security_policy: str | None = API_CSP
    content_security_policy_by_path: Mapping[str, str | None] = field(default_factory=dict)
    permissions_policy: str | None = DEFAULT_PERMISSIONS_POLICY
    cache_control: str | None = "no-store"
    hsts: HSTS | None = None
    custom: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "custom", frozen_map(self.custom))
        object.__setattr__(
            self,
            "content_security_policy_by_path",
            frozen_map(self.content_security_policy_by_path),
        )
        if self.frame_options is not None and self.frame_options.upper() not in _FRAME_OPTIONS:
            raise fail(
                f"frame_options must be DENY or SAMEORIGIN, not {self.frame_options!r}",
                section=SECTION,
                hint="ALLOW-FROM is obsolete: use the CSP's frame-ancestors instead.",
            )
        if self.referrer_policy is not None:
            unknown = [
                p for p in self.referrer_policy.split(",") if p.strip() not in _REFERRER_POLICIES
            ]
            if unknown:
                raise fail(f"Unknown referrer_policy {unknown}", section=SECTION)
        for prefix in self.content_security_policy_by_path:
            if not prefix.startswith("/"):
                raise fail(f"CSP path {prefix!r} must start with '/'", section=SECTION)
        check_tokens(self.custom, "custom header", section=SECTION)
        values: list[tuple[str, Any]] = [
            ("frame_options", self.frame_options),
            ("referrer_policy", self.referrer_policy),
            ("content_security_policy", self.content_security_policy),
            ("permissions_policy", self.permissions_policy),
            ("cache_control", self.cache_control),
            *self.custom.items(),
            *self.content_security_policy_by_path.items(),
        ]
        for name, value in values:
            if value is not None:
                check_value(value, name, section=SECTION)

    def csp_for(self, path: str) -> str | None:
        """The ``Content-Security-Policy`` of an answer at ``path``."""
        best: str | None = None
        for prefix in self.content_security_policy_by_path:
            if _under(path, prefix) and (best is None or len(prefix) > len(best)):
                best = prefix
        return (
            self.content_security_policy
            if best is None
            else self.content_security_policy_by_path[best]
        )

    def headers_for(self, path: str, *, https: bool) -> list[tuple[str, str]]:
        """The headers an answer at ``path`` gets (lower-case names). The
        adapter adds those the answer doesn't already carry."""
        out: list[tuple[str, str]] = []
        if self.content_type_options:
            out.append(("x-content-type-options", "nosniff"))
        if self.frame_options is not None:
            out.append(("x-frame-options", self.frame_options.upper()))
        if self.referrer_policy is not None:
            out.append(("referrer-policy", self.referrer_policy))
        csp = self.csp_for(path)
        if csp is not None:
            out.append(("content-security-policy", csp))
        if self.permissions_policy is not None:
            out.append(("permissions-policy", self.permissions_policy))
        if self.cache_control is not None:
            out.append(("cache-control", self.cache_control))
        if self.hsts is not None and https:
            out.append(("strict-transport-security", self.hsts.value()))
        out.extend((name.lower(), value) for name, value in self.custom.items())
        return out


def _under(path: str, prefix: str) -> bool:
    prefix = prefix.rstrip("/")
    return path == prefix or path.startswith(prefix + "/") or prefix == ""


__all__ = [
    "API_CSP",
    "DEFAULT_PERMISSIONS_POLICY",
    "HSTS",
    "SWAGGER_UI_CSP",
    "SecurityHeaders",
]
