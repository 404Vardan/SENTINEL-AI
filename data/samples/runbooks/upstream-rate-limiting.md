---
id: upstream-rate-limiting
title: Upstream rate limiting (HTTP 429) and retry storms
services: [gateway, third-party]
tags: [upstream_rate_limited, rate_limit, http_429, retry]
severity: SEV3
---

# Upstream rate limiting and retry storms

A dependency returns HTTP 429 Too Many Requests. Aggressive client retries without back-off amplify the load and keep the client throttled.

## Symptoms

- `429 Too Many Requests`, `rate limit exceeded`, `Retry-After` headers in responses.
- Retry counters climbing; the same request ID retried many times within seconds.

## Diagnosis

1. Count 429 responses per upstream in the gateway access log:

```bash
grep ' 429 ' /var/log/nginx/access.log | awk '{print $7}' | sort | uniq -c | sort -rn | head
```

## Mitigation

1. Reduce the worker concurrency that calls the throttled upstream:

```bash
kubectl scale deployment/<worker-deployment> -n production --replicas=2
```

## Resolution

- Implement exponential back-off with jitter and honour `Retry-After`; add a client-side rate limiter or request a quota increase.

## Verification

- 429 rate falls below 1% of requests to the upstream.
