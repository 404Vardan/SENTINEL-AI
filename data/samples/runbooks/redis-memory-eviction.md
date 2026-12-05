---
id: redis-memory-eviction
title: Redis maxmemory reached / evictions
services: [redis, cache]
tags: [redis_memory_eviction, redis, cache, memory, eviction]
severity: SEV3
---

# Redis maxmemory reached and evictions

Redis hits `maxmemory`. With `noeviction` writes are rejected; with an LRU policy keys are evicted and the cache hit rate collapses, pushing load to the database.

## Symptoms

- `OOM command not allowed when used memory > 'maxmemory'`.
- Sharp increase in `evicted_keys`; cache hit ratio drops.
- Database load and latency rise at the same time as cache misses.

## Diagnosis

1. Check memory usage and eviction counters:

```bash
redis-cli -h $REDIS_HOST INFO memory
redis-cli -h $REDIS_HOST INFO stats | grep -E "evicted_keys|keyspace_(hits|misses)"
```

2. Find the biggest keys:

```bash
redis-cli -h $REDIS_HOST --bigkeys
```

## Mitigation

1. Switch to an LRU policy so writes are not rejected (requires approval):

```bash
redis-cli -h $REDIS_HOST CONFIG SET maxmemory-policy allkeys-lru
```

## Resolution

- Set TTLs on cache keys, shrink large values, or scale the Redis instance.

## Verification

```bash
redis-cli -h $REDIS_HOST INFO memory | grep used_memory_human
```

- `OOM command not allowed` errors stop and hit ratio recovers.
