# Changelog: resource-engine-memcached

Notable changes to this package, newest first. Versions follow
[semantic versioning](https://semver.org) with the project's
[stability rules](https://github.com/EloiSans/python-resource-engine/blob/main/docs/stability.md).

## Unreleased

First release (0.1.0.dev0 is a development version, not on PyPI yet).

- `MemcachedRateLimitStore` raises `StorageFailed` when Memcached can't be reached; `fail_open` is now the limiter's default policy (`SlidingWindowLimiter(on_store_failure=...)` overrides it), and failing open logs an error and reports a `store_error`
- Memcached: shared rate-limit counters (`MemcachedRateLimitStore`) and record cache (`MemcachedCache`)
