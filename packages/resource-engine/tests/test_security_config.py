"""Security policies: validation when they're built, and the decisions they
make on their own (headers, CORS, CSRF, outbound destinations, limits)."""

from __future__ import annotations

import ipaddress

import pytest
from resource_engine.errors import ConfigurationError, PermissionDenied
from resource_engine.security import (
    HSTS,
    SWAGGER_UI_CSP,
    ConcurrencyPolicy,
    CORSPolicy,
    CSRFPolicy,
    DestinationNotAllowed,
    LimitOverride,
    OutboundPolicy,
    RequestLimits,
    ResourceLimits,
    SecurityConfig,
    SecurityHeaders,
)
from resource_engine.security.patterns import most_specific_first

# ------------------------------------------------------------------ defaults


def test_secure_defaults():
    config = SecurityConfig()
    assert config.cors is None and config.csrf is None and config.concurrency is None
    headers = dict(config.headers.headers_for("/invoices", https=True))
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "no-referrer"
    assert "frame-ancestors 'none'" in headers["content-security-policy"]
    assert headers["cache-control"] == "no-store"
    assert "strict-transport-security" not in headers  # HSTS needs opting in
    assert config.request_limits.max_body_bytes == 1024 * 1024
    assert config.resource_limits.max_expand_depth == 3


def test_config_parts_are_type_checked():
    with pytest.raises(ConfigurationError):
        SecurityConfig(cors={"allow_origins": ["*"]})  # type: ignore[arg-type]


def test_config_is_immutable():
    config = SecurityConfig()
    with pytest.raises(AttributeError):
        config.cors = CORSPolicy(["https://a.example.com"])  # type: ignore[misc]
    cors = CORSPolicy(["https://a.example.com"])
    assert isinstance(cors.allow_origins, tuple)
    headers = SecurityHeaders(custom={"X-Team": "a"})
    with pytest.raises(TypeError):
        headers.custom["X-Team"] = "b"  # type: ignore[index]


# ------------------------------------------------------------------ headers


def test_hsts_only_over_https_and_validated():
    headers = SecurityHeaders(hsts=HSTS(max_age=600, include_subdomains=False))
    assert dict(headers.headers_for("/", https=True))["strict-transport-security"] == "max-age=600"
    assert "strict-transport-security" not in dict(headers.headers_for("/", https=False))
    assert HSTS(preload=True).value() == "max-age=31536000; includeSubDomains; preload"
    with pytest.raises(ConfigurationError):
        HSTS(preload=True, max_age=600)
    with pytest.raises(ConfigurationError):
        HSTS(preload=True, include_subdomains=False)


def test_headers_can_be_turned_off_one_by_one():
    headers = SecurityHeaders(
        content_type_options=False,
        frame_options=None,
        referrer_policy=None,
        content_security_policy=None,
        permissions_policy=None,
        cache_control=None,
    )
    assert headers.headers_for("/", https=True) == []


def test_csp_per_path_for_documentation_pages():
    headers = SecurityHeaders(
        content_security_policy_by_path={"/docs": SWAGGER_UI_CSP, "/docs/raw": None}
    )
    assert headers.csp_for("/docs") == SWAGGER_UI_CSP
    assert headers.csp_for("/docs/oauth2-redirect") == SWAGGER_UI_CSP
    assert headers.csp_for("/docs/raw/x") is None  # the longest prefix wins
    assert headers.csp_for("/docsearch") == headers.content_security_policy  # not a prefix
    with pytest.raises(ConfigurationError):
        SecurityHeaders(content_security_policy_by_path={"docs": SWAGGER_UI_CSP})


@pytest.mark.parametrize(
    "options",
    [
        {"frame_options": "ALLOW-FROM https://x.example.com"},
        {"referrer_policy": "everything"},
        {"custom": {"Bad Header": "x"}},
        {"custom": {"X-Ok": "line\r\nSet-Cookie: a=b"}},  # header injection
        {"content_security_policy": "default-src 'none'\n"},
    ],
)
def test_invalid_headers_are_refused(options):
    with pytest.raises(ConfigurationError):
        SecurityHeaders(**options)


def test_custom_headers_are_sent():
    headers = SecurityHeaders(custom={"Cross-Origin-Opener-Policy": "same-origin"})
    assert ("cross-origin-opener-policy", "same-origin") in headers.headers_for("/", https=False)


# ------------------------------------------------------------------ CORS


def test_cors_never_allows_wildcard_with_credentials():
    with pytest.raises(ConfigurationError, match="explicit origins"):
        CORSPolicy(["*"], allow_credentials=True)


@pytest.mark.parametrize(
    "origin",
    [
        "null",
        "https://*.example.com",
        "https://a.example.com/path",
        "ftp://a.example.com",
        "https://user:pw@a.example.com",
        "a.example.com",
        "",
    ],
)
def test_cors_refuses_origins_that_are_not_origins(origin):
    with pytest.raises(ConfigurationError):
        CORSPolicy([origin])


def test_cors_refuses_bad_lists():
    with pytest.raises(ConfigurationError):
        CORSPolicy([])
    with pytest.raises(ConfigurationError):
        CORSPolicy("https://a.example.com")  # type: ignore[arg-type]  # a string, not a list
    with pytest.raises(ConfigurationError):
        CORSPolicy(["*", "https://a.example.com"])
    with pytest.raises(ConfigurationError):
        CORSPolicy(["https://a.example.com"], allow_headers=["*"])
    with pytest.raises(ConfigurationError):
        CORSPolicy(["https://a.example.com"], max_age=10**6)


def test_cors_does_not_reflect_arbitrary_origins():
    cors = CORSPolicy(["https://app.example.com"], allow_credentials=True)
    assert cors.response_headers("https://evil.example.com") == []
    assert cors.response_headers("https://app.example.com.evil.com") == []
    assert cors.response_headers("null") == []
    assert cors.response_headers(None) == []
    headers = dict(cors.response_headers("https://APP.example.com:443"))
    # the configured origin, not the request's spelling of it
    assert headers["access-control-allow-origin"] == "https://app.example.com"
    assert headers["access-control-allow-credentials"] == "true"
    assert "RateLimit-Remaining" in headers["access-control-expose-headers"]
    assert cors.vary == "Origin"


def test_cors_any_origin_without_credentials():
    cors = CORSPolicy(["*"])
    headers = dict(cors.response_headers("https://anyone.example.com"))
    assert headers["access-control-allow-origin"] == "*"
    assert "access-control-allow-credentials" not in headers


def test_cors_preflight():
    cors = CORSPolicy(["https://app.example.com"], max_age=300)
    allowed = dict(cors.preflight("https://app.example.com", "patch", "Authorization, If-Match"))
    assert allowed["access-control-allow-origin"] == "https://app.example.com"
    assert "PATCH" in allowed["access-control-allow-methods"]
    assert allowed["access-control-max-age"] == "300"
    assert "Idempotency-Key" in allowed["access-control-allow-headers"]
    assert cors.preflight("https://evil.example.com", "GET", None) is None
    assert cors.preflight("https://app.example.com", "TRACE", None) is None
    assert cors.preflight("https://app.example.com", "GET", "X-Evil") is None


def test_cors_from_environment_text():
    cors = CORSPolicy.from_origins(
        "https://a.example.com, https://b.example.com:8443 ", allow_credentials=True
    )
    assert cors.allow_origins == ("https://a.example.com", "https://b.example.com:8443")


# ------------------------------------------------------------------ CSRF

OWN = "https://api.example.com"


def csrf_check(policy: CSRFPolicy, **request) -> None:
    defaults = {
        "method": "POST",
        "path": "/invoices",
        "own_origin": OWN,
        "headers": {"origin": OWN, "x-csrf-token": "t0k"},
        "cookies": {"__Host-csrf": "t0k", "session": "s"},
    }
    policy.check(**{**defaults, **request})


def test_csrf_accepts_same_origin_with_token():
    csrf_check(CSRFPolicy())


@pytest.mark.parametrize(
    "request_overrides",
    [
        {"headers": {"origin": "https://evil.example.com", "x-csrf-token": "t0k"}},
        {"headers": {"x-csrf-token": "t0k"}},  # no origin, no referer
        {"headers": {"origin": "null", "x-csrf-token": "t0k"}},
        {"headers": {"origin": OWN}},  # no token
        {"headers": {"origin": OWN, "x-csrf-token": "other"}},
        {"headers": {"origin": "https://api.example.com.evil.com", "x-csrf-token": "t0k"}},
        {"cookies": {"session": "s"}, "headers": {"origin": OWN, "x-csrf-token": ""}},
    ],
)
def test_csrf_refuses_forged_writes(request_overrides):
    with pytest.raises(PermissionDenied) as caught:
        csrf_check(CSRFPolicy(), **request_overrides)
    assert caught.value.details["reason"] == "csrf"


def test_csrf_falls_back_to_referer_and_trusted_origins():
    policy = CSRFPolicy(trusted_origins=["https://app.example.com"])
    csrf_check(
        policy,
        headers={"referer": "https://app.example.com/page?x=1", "x-csrf-token": "t0k"},
    )
    with pytest.raises(PermissionDenied):
        csrf_check(policy, headers={"referer": "https://evil.example.com/", "x-csrf-token": "t0k"})


def test_csrf_skips_safe_methods_cookieless_requests_and_exempt_paths():
    policy = CSRFPolicy(exempt_paths=["/hooks"])
    csrf_check(policy, method="GET", headers={})
    csrf_check(policy, cookies={}, headers={})  # bearer tokens: nothing to forge
    csrf_check(policy, path="/hooks/stripe", headers={})
    with pytest.raises(PermissionDenied):
        csrf_check(policy, path="/hooksx", headers={})
    with pytest.raises(PermissionDenied):  # an unparsable own origin trusts nobody
        csrf_check(policy, own_origin="not an origin", headers={"origin": "x"})


def test_csrf_configuration():
    with pytest.raises(ConfigurationError):
        CSRFPolicy(same_site="none", secure=False, cookie_name="csrf")
    with pytest.raises(ConfigurationError):
        CSRFPolicy(secure=False)  # a __Host- cookie needs Secure
    with pytest.raises(ConfigurationError):
        CSRFPolicy(trusted_origins=["*"])
    assert len(CSRFPolicy.new_token()) >= 43


def test_cors_credentials_need_csrf_trust():
    cors = CORSPolicy(["https://app.example.com"], allow_credentials=True)
    with pytest.raises(ConfigurationError, match="CSRF"):
        SecurityConfig(cors=cors, csrf=CSRFPolicy())
    SecurityConfig(cors=cors, csrf=CSRFPolicy(trusted_origins=["https://app.example.com"]))


# ------------------------------------------------------------------ outbound


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "::1",
        "10.0.0.5",
        "192.168.1.1",
        "172.16.0.1",
        "100.64.0.1",  # carrier-grade NAT
        "169.254.169.254",  # cloud metadata
        "fd00:ec2::254",
        "0.0.0.0",  # noqa: S104 - an address refused, not a bind
        "::ffff:127.0.0.1",  # IPv4-mapped loopback
        "::ffff:169.254.169.254",
        "2002:7f00:1::",  # 6to4 around 127.0.0.1
        "64:ff9b::a9fe:a9fe",  # NAT64 around 169.254.169.254
        "fe80::1",
        "224.0.0.1",
    ],
)
def test_outbound_refuses_internal_addresses_by_default(address):
    policy = OutboundPolicy()
    assert not policy.address_allowed(address)
    with pytest.raises(DestinationNotAllowed) as caught:
        policy.check_address("rebound.example.com", address)
    assert caught.value.code == "RE-E501"
    assert address not in caught.value.message  # the address is not echoed


def test_outbound_allows_public_addresses():
    policy = OutboundPolicy()
    assert policy.address_allowed("93.184.215.14")
    assert policy.address_allowed(ipaddress.ip_address("2606:2800:21f:cb07:6820:80da:af6b:8b2c"))


def test_outbound_explicit_trust():
    private = OutboundPolicy(allow_private=True)
    assert private.address_allowed("10.0.0.5")
    assert not private.address_allowed("169.254.169.254")  # metadata stays refused
    assert not private.address_allowed("127.0.0.1")
    narrow = OutboundPolicy(allowed_networks=["10.20.0.0/16"])
    assert narrow.address_allowed("10.20.3.4") and not narrow.address_allowed("10.21.0.1")
    blocked = OutboundPolicy(allow_private=True, blocked_networks=["10.9.0.0/16"])
    assert not blocked.address_allowed("10.9.0.1")
    assert OutboundPolicy(allow_loopback=True).address_allowed("127.0.0.1")


def test_outbound_urls():
    policy = OutboundPolicy(allowed_hosts=["api.example.com", "*.partner.example"])
    assert policy.check_url("https://api.example.com/v1") == ("api.example.com", 443)
    assert policy.check_url("https://eu.partner.example:8443/x") == ("eu.partner.example", 8443)
    for url in [
        "http://api.example.com/",  # only https by default
        "https://other.example.com/",
        "https://partner.example/",  # *.domain is its subdomains only
        "https://user:pw@api.example.com/",
        "file:///etc/passwd",
        "https:///nohost",
    ]:
        with pytest.raises(DestinationNotAllowed):
            policy.check_url(url)
    with pytest.raises(DestinationNotAllowed):  # literal addresses are checked at once
        OutboundPolicy().check_url("https://169.254.169.254/latest/meta-data/")
    with pytest.raises(DestinationNotAllowed):
        OutboundPolicy().check_url("https://[::ffff:127.0.0.1]/")


def test_outbound_configuration():
    with pytest.raises(ConfigurationError):
        OutboundPolicy(schemes=["ftp"])
    with pytest.raises(ConfigurationError):
        OutboundPolicy(allowed_networks=["not a network"])
    with pytest.raises(ConfigurationError):
        OutboundPolicy(allowed_hosts=["*"])
    with pytest.raises(ConfigurationError):
        OutboundPolicy(connect_timeout=0)


# ------------------------------------------------------------------ limits


def test_request_limits_validation():
    assert RequestLimits(max_body_bytes=None).max_body_bytes is None
    with pytest.raises(ConfigurationError):
        RequestLimits(max_body_bytes=0)
    with pytest.raises(ConfigurationError):
        RequestLimits(timeout=-1)
    with pytest.raises(ConfigurationError):
        RequestLimits(max_body_bytes=10, max_upload_bytes=5)


def test_resource_limits_overrides_most_specific_wins():
    limits = ResourceLimits(
        max_page_size=100,
        max_filters=10,
        actions={
            "*:list": LimitOverride(max_page_size=50),
            "reports:*": LimitOverride(max_filters=20),
            "reports:list": LimitOverride(max_page_size=1000),
        },
    )
    reports = limits.for_action("reports:list")
    assert reports.max_page_size == 1000 and reports.max_filters == 20
    invoices = limits.for_action("invoices:list")
    assert invoices.max_page_size == 50 and invoices.max_filters == 10
    assert limits.for_action("invoices:get").max_page_size == 100
    assert limits.page_size(500) == 100 and limits.page_size(20) == 20
    assert ResourceLimits().page_size(500) == 500


def test_resource_limits_validation():
    with pytest.raises(ConfigurationError):
        ResourceLimits(max_expand_depth=0)
    with pytest.raises(ConfigurationError):
        ResourceLimits(actions={"*:list": {"max_page_size": 5}})  # type: ignore[dict-item]
    with pytest.raises(ConfigurationError):
        LimitOverride(max_records=-1)


def test_pattern_specificity():
    patterns = ["*", "*:action:*", "invoices:*", "invoices:action:export"]
    assert most_specific_first(patterns, "invoices:action:export") == [
        "invoices:action:export",
        "invoices:*",
        "*:action:*",
        "*",
    ]
    assert most_specific_first(patterns, "customers:list") == ["*"]


def test_concurrency_lease_must_outlast_the_timeout():
    with pytest.raises(ConfigurationError, match="lease"):
        SecurityConfig(
            request_limits=RequestLimits(timeout=60), concurrency=ConcurrencyPolicy(lease=30)
        )
    SecurityConfig(request_limits=RequestLimits(timeout=60), concurrency=ConcurrencyPolicy())
