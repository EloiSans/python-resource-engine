# resource-engine-redis

Redis and Valkey adapters for Resource Engine, on `redis-py` (asyncio):

- `RedisRateLimitStore`: rate-limit counters shared by every instance
  (`RateLimiter`, see [rate limits](https://github.com/EloiSans/python-resource-engine/blob/main/docs/rate-limits.md)), one atomic
  script call per check, cluster-safe keys. If the store can't be reached,
  the limiter lets requests through by default (`fail_open`), logs an error
  and reports it; `on_store_failure="deny"` refuses them instead.
- `RedisConcurrencyLimiter`: concurrency slots shared by every instance
  ([security](https://github.com/EloiSans/python-resource-engine/blob/main/docs/security.md#concurrency-limits)),
  as leases in a sorted set that expire on their own.
- `RedisCache`: the manager's record cache, shared by every instance
  ([caching](https://github.com/EloiSans/python-resource-engine/blob/main/docs/caching.md)); entries pickled and signed with HMAC.

Tested against `valkey/valkey:8-alpine` (see `compose.emulators.yaml`, port 6380).
See the [adapter catalogue](https://github.com/EloiSans/python-resource-engine/blob/main/docs/adapters.md). Part of [Resource Engine](https://github.com/EloiSans/python-resource-engine#readme).
