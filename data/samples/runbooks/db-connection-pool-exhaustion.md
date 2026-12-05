---
id: db-connection-pool-exhaustion
title: PostgreSQL connection pool exhaustion
services: [orders-api, payments-api, postgres]
tags: [db_connection_pool_exhaustion, database, postgres, connection_pool, timeout]
severity: SEV2
---

# PostgreSQL connection pool exhaustion

Application instances cannot obtain a database connection from their pool (HikariCP / pgbouncer / SQLAlchemy). Requests queue, then time out, and upstream services report 5xx or timeouts.

## Symptoms

- Log lines such as `Connection is not available, request timed out after 30000ms` or `QueuePool limit of size 20 overflow 10 reached`.
- `FATAL: sorry, too many clients already` or `remaining connection slots are reserved` from PostgreSQL.
- Latency of database-backed endpoints rises sharply; upstream gateways log 504 Gateway Timeout.
- Pool metrics show `active == max` and a growing `pending` count.

## Diagnosis

1. Check how many connections are open per application and per state:

```bash
psql -h $PGHOST -U $PGUSER -d $PGDATABASE -c "SELECT application_name, state, count(*) FROM pg_stat_activity GROUP BY 1,2 ORDER BY 3 DESC;"
```

2. Find long-running or idle-in-transaction sessions that hold connections:

```bash
psql -h $PGHOST -U $PGUSER -d $PGDATABASE -c "SELECT pid, now() - xact_start AS age, state, left(query, 80) FROM pg_stat_activity WHERE state <> 'idle' ORDER BY age DESC LIMIT 20;"
```

3. Compare the configured server limit with the sum of all application pool sizes:

```bash
psql -h $PGHOST -U $PGUSER -d $PGDATABASE -c "SHOW max_connections;"
```

## Mitigation

1. Terminate sessions that have been idle in transaction for more than 5 minutes (requires approval from the database owner):

```bash
psql -h $PGHOST -U $PGUSER -d $PGDATABASE -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE state = 'idle in transaction' AND now() - state_change > interval '5 minutes';"
```

2. If one deployment is leaking connections, restart it to release its pool:

```bash
kubectl rollout restart deployment/orders-api -n production
```

## Resolution

- Fix the connection leak (missing `close()` / context manager, transaction left open on an exception path).
- Size pools so that `sum(pool_size x replicas) < max_connections - reserved`; introduce pgbouncer in transaction mode if replicas scale horizontally.
- Set `idle_in_transaction_session_timeout` on the database role.

## Verification

```bash
kubectl rollout status deployment/orders-api -n production
```

- Pool `pending` returns to 0, p99 latency of database-backed endpoints returns to baseline, and no new `Connection is not available` errors for 15 minutes.
