# Held-out detection probes (offline mode)

Error wordings written after the detection rules were frozen. They are **not** used to tune the rules,
so these numbers measure generalisation, unlike the scenario suite (which shares its authors' wording).

| Metric | Value |
|---|---|
| positives | 21 |
| negatives | 8 |
| detection_recall | 38.1% |
| wrong_cause_rate | 0.0% |
| missed_rate | 61.9% |
| false_positive_rate | 0.0% |
| precision_of_named_causes | 100.0% |
| confirmed_when_wrong | 0 |
| affected_service_accuracy | 100.0% |
| commands_when_undetected | 0 |
| citation_errors | 0 |

| Probe | Expected | Got | Status | Outcome |
|---|---|---|---|---|
| dbcp-idle-timeout | db_connection_pool_exhaustion | — | undetermined | missed |
| dotnet-pool-timeout | db_connection_pool_exhaustion | — | undetermined | missed |
| psycopg2-pool-exhausted | db_connection_pool_exhaustion | — | undetermined | missed |
| pg-reserved-slots | db_connection_pool_exhaustion | db_connection_pool_exhaustion | confirmed | correct |
| kernel-oom-killer | oom_kill | — | undetermined | missed |
| go-runtime-oom | oom_kill | — | undetermined | missed |
| node-heap-oom | oom_kill | oom_kill | confirmed | correct |
| container-exit-137 | oom_kill | oom_kill | confirmed | correct |
| node-cert-expired | tls_certificate_expired | — | undetermined | missed |
| curl-60-expired | tls_certificate_expired | — | undetermined | missed |
| java-pkix-expired | tls_certificate_expired | tls_certificate_expired | confirmed | correct |
| disk-quota | disk_full | — | undetermined | missed |
| node-enospc | disk_full | disk_full | confirmed | correct |
| pg-extend-file | disk_full | disk_full | confirmed | correct |
| dotnet-no-such-host | dns_resolution_failure | — | undetermined | missed |
| node-enotfound | dns_resolution_failure | dns_resolution_failure | confirmed | correct |
| java-unknown-host | dns_resolution_failure | dns_resolution_failure | confirmed | correct |
| status-429-quota | upstream_rate_limited | — | undetermined | missed |
| stripe-rate-limit | upstream_rate_limited | — | undetermined | missed |
| redis-maxmemory-evict | redis_memory_eviction | — | undetermined | missed |
| kafka-lag-falling-behind | kafka_consumer_lag | — | undetermined | missed |
| benign-404 | — (benign) | — | undetermined | correct |
| benign-validation | — (benign) | — | undetermined | correct |
| benign-client-disconnect | — (benign) | — | undetermined | correct |
| benign-card-declined | — (benign) | — | undetermined | correct |
| benign-retry | — (benign) | — | undetermined | correct |
| benign-bad-password | — (benign) | — | undetermined | correct |
| benign-cache-miss | — (benign) | — | undetermined | correct |
| benign-deprecated-api | — (benign) | — | undetermined | correct |
