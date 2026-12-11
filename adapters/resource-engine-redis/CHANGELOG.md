# Changelog: resource-engine-redis

Notable changes to this package, newest first. Versions follow
[semantic versioning](https://semver.org) with the project's
[stability rules](https://github.com/EloiSans/python-resource-engine/blob/main/docs/stability.md).

## Unreleased

First release (0.1.0.dev0 is a development version, not on PyPI yet).

- Redis/Valkey: shared rate-limit counters (`RedisRateLimitStore`) and record cache (`RedisCache`)
- `RedisConcurrencyLimiter`: concurrency slots shared by every instance (`SecurityConfig.concurrency`), leases scored by Redis's own clock, taken in one atomic script, passing `ConcurrencyLimiterContract`
- `RedisRateLimitStore` raises `StorageFailed` when Redis can't be reached; `fail_open` is now the limiter's default policy (`SlidingWindowLimiter(on_store_failure=...)` overrides it), and failing open logs an error and reports a `store_error`
