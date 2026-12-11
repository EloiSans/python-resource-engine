"""CORS: which other origins' pages may call the API from a browser (see
docs/security.md#cors).

```python
CORSPolicy(["https://app.example.com"])
CORSPolicy.from_origins(os.environ["CORS_ORIGINS"], allow_credentials=True)
```

Off unless configured. Origins are compared exactly: the policy never
reflects whatever ``Origin`` a request sends, and refuses ``*`` together
with credentials when it's built. The decisions are made here; the HTTP
adapter only reads the request's headers and writes the answer's.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from resource_engine.security._validation import check_tokens, fail, freeze

SECTION = "cors"

#: Request headers the engine's routes read.
DEFAULT_ALLOW_HEADERS = (
    "Authorization",
    "Content-Type",
    "Accept",
    "Accept-Language",
    "Idempotency-Key",
    "If-Match",
    "If-None-Match",
    "X-API-Key",
    "DPoP",
)

#: Response headers the engine sets that scripts may read.
DEFAULT_EXPOSE_HEADERS = (
    "ETag",
    "Location",
    "Content-Language",
    "RateLimit-Limit",
    "RateLimit-Remaining",
    "RateLimit-Reset",
    "Retry-After",
    "Deprecation",
    "Sunset",
    "Link",
    "X-Request-Id",
)

DEFAULT_ALLOW_METHODS = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE")

#: The longest preflight cache browsers honour (Firefox: 24 h; Chromium caps at 2 h).
MAX_AGE_LIMIT = 86_400


@dataclass(frozen=True)
class CORSPolicy:
    """Cross-origin requests from browsers.

    Attributes:
        allow_origins: Origins allowed to call the API
            (``https://app.example.com``: scheme, host and port only), or
            ``["*"]`` for any origin without credentials (public, read-only
            APIs). Compared exactly, case-insensitively; ``null`` is refused.
        allow_methods: Methods a preflight may ask for.
        allow_headers: Request headers a preflight may ask for.
        expose_headers: Response headers scripts may read (the engine's
            ``ETag``, ``RateLimit-*``, ``Retry-After``... by default).
        allow_credentials: Let browsers send cookies and HTTP authentication
            and read the answer. Bearer tokens set by scripts don't need it.
            Never together with ``*``.
        max_age: Seconds browsers may cache a preflight's answer.
    """

    allow_origins: Sequence[str]
    allow_methods: Sequence[str] = DEFAULT_ALLOW_METHODS
    allow_headers: Sequence[str] = DEFAULT_ALLOW_HEADERS
    expose_headers: Sequence[str] = DEFAULT_EXPOSE_HEADERS
    allow_credentials: bool = False
    max_age: int = 600

    def __post_init__(self) -> None:
        origins = freeze(self.allow_origins, "allow_origins", section=SECTION)
        if not origins:
            raise fail(
                "CORSPolicy needs at least one origin",
                section=SECTION,
                hint="Leave cors=None to keep CORS off.",
            )
        wildcard = "*" in origins
        if wildcard and len(origins) > 1:
            raise fail("'*' can't be combined with other origins", section=SECTION)
        if wildcard and self.allow_credentials:
            raise fail(
                "allow_credentials=True needs explicit origins, not '*'",
                section=SECTION,
                hint="List the front ends' origins: browsers refuse '*' with "
                "credentials, and reflecting any origin would let every site act "
                "as the signed-in user.",
            )
        object.__setattr__(
            self, "allow_origins", origins if wildcard else tuple(_origin(o) for o in origins)
        )
        for name in ("allow_methods", "allow_headers", "expose_headers"):
            values = freeze(getattr(self, name), name, section=SECTION)
            if "*" in values:
                raise fail(
                    f"{name} must be listed, not '*'",
                    section=SECTION,
                    hint="Browsers ignore '*' with credentials; name what the API uses.",
                )
            check_tokens(values, name, section=SECTION)
            if name == "allow_methods":
                values = tuple(v.upper() for v in values)
            object.__setattr__(self, name, values)
        if not 0 <= self.max_age <= MAX_AGE_LIMIT:
            raise fail(f"max_age must be between 0 and {MAX_AGE_LIMIT}", section=SECTION)

    @classmethod
    def from_origins(cls, origins: str, **options: Any) -> CORSPolicy:
        """A policy from a comma- or space-separated list, as an environment
        variable holds it (``"https://a.example.com, https://b.example.com"``)."""
        return cls([o for o in origins.replace(",", " ").split() if o], **options)

    @property
    def any_origin(self) -> bool:
        """Whether any origin is allowed (``["*"]``)."""
        return self.allow_origins == ("*",)

    def allows(self, origin: str | None) -> bool:
        """Whether a request from ``origin`` may read the answer."""
        if not origin:
            return False
        if self.any_origin:
            return True
        return _normalize(origin) in self.allow_origins

    def response_headers(self, origin: str | None) -> list[tuple[str, str]]:
        """Headers of an actual (not preflight) answer to ``origin``, errors
        included; none when the origin isn't allowed."""
        if not self.allows(origin):
            return []
        out = [("access-control-allow-origin", self._allow_origin(origin))]
        if self.allow_credentials:
            out.append(("access-control-allow-credentials", "true"))
        if self.expose_headers:
            out.append(("access-control-expose-headers", ", ".join(self.expose_headers)))
        return out

    def preflight(
        self, origin: str | None, method: str | None, request_headers: str | None
    ) -> list[tuple[str, str]] | None:
        """The headers of the answer to a preflight (``OPTIONS`` with
        ``Access-Control-Request-Method``), or ``None`` to refuse it: an
        origin, method or header the policy doesn't allow."""
        if not self.allows(origin) or not method or method.upper() not in self.allow_methods:
            return None
        asked = [h.strip().lower() for h in (request_headers or "").split(",") if h.strip()]
        allowed = {h.lower() for h in self.allow_headers}
        if any(h not in allowed for h in asked):
            return None
        out = [
            ("access-control-allow-origin", self._allow_origin(origin)),
            ("access-control-allow-methods", ", ".join(self.allow_methods)),
            ("access-control-max-age", str(self.max_age)),
        ]
        if self.allow_headers:
            out.append(("access-control-allow-headers", ", ".join(self.allow_headers)))
        if self.allow_credentials:
            out.append(("access-control-allow-credentials", "true"))
        return out

    def _allow_origin(self, origin: str | None) -> str:
        """``Access-Control-Allow-Origin``: ``*``, or the configured origin the
        request matched (never the request's own text)."""
        return "*" if self.any_origin else str(_normalize(origin or ""))

    @property
    def vary(self) -> str:
        """The ``Vary`` value answers need, so caches keep one copy per origin."""
        return "Origin"


def _origin(value: str) -> str:
    """A configured origin, normalized; anything but ``scheme://host[:port]``
    (paths, ``null``, credentials, wildcards) raises."""
    normalized = _normalize(value)
    if normalized is None:
        raise fail(
            f"Origin {value!r} must be scheme://host[:port]",
            section=SECTION,
            hint="For example https://app.example.com (no path, no wildcard, not 'null').",
        )
    return normalized


def _normalize(value: str) -> str | None:
    """``scheme://host[:port]`` in lower case without a default port, or
    ``None`` when ``value`` is not such an origin."""
    text = value.strip()
    if not text or text.lower() == "null" or "*" in text:
        return None
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        return None
    if (
        parts.scheme not in {"http", "https"}
        or not parts.hostname
        or parts.username
        or parts.password
        or parts.path not in {"", "/"}
        or parts.query
        or parts.fragment
    ):
        return None
    default = {"http": 80, "https": 443}[parts.scheme]
    host = parts.hostname
    if ":" in host:  # IPv6
        host = f"[{host}]"
    suffix = f":{port}" if port is not None and port != default else ""
    return f"{parts.scheme}://{host}{suffix}"


__all__ = [
    "DEFAULT_ALLOW_HEADERS",
    "DEFAULT_ALLOW_METHODS",
    "DEFAULT_EXPOSE_HEADERS",
    "CORSPolicy",
]
