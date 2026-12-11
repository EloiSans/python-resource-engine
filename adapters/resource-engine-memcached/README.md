# resource-engine-memcached

Memcached adapters for Resource Engine, on `emcache` (asyncio, several nodes
with client-side hashing, TLS and SASL):

- `MemcachedRateLimitStore`: rate-limit counters shared by every instance
  (`RateLimiter`, see [rate limits](https://github.com/EloiSans/python-resource-engine/blob/main/docs/rate-limits.md)).
  Counters are `incr`, or `add` with their expiry the first time, so instances
  never count past a limit together. If the store can't be reached, the
  limiter lets requests through by default (`fail_open`), logs an error and
  reports it; `on_store_failure="deny"` refuses them instead.
- `MemcachedCache`: the manager's record cache, shared by every instance
  ([caching](https://github.com/EloiSans/python-resource-engine/blob/main/docs/caching.md));
  entries pickled and signed with HMAC. It is an `AtomicCache` (`add`), so it
  also refuses replayed DPoP proofs.

Keys that Memcached doesn't take (over 250 bytes, spaces, non-ASCII) are
replaced by their SHA-256. `emcache` ships wheels for Linux and macOS; on
Windows it builds from source.

Tested against `memcached:1.6` (see `compose.emulators.yaml`, port 11212).
See the [adapter catalogue](https://github.com/EloiSans/python-resource-engine/blob/main/docs/adapters.md). Part of [Resource Engine](https://github.com/EloiSans/python-resource-engine#readme).
