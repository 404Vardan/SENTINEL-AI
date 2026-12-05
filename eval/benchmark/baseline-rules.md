# SENTINEL incident benchmark (offline)

| Metric | development | held-out |
|---|---|---|
| scenarios | 12 | 12 |
| incidents | 11 | 9 |
| healthy | 1 | 3 |
| detection_precision | 100.0% | 100.0% |
| detection_recall | 100.0% | 77.8% |
| false_positive_rate | 0.0% | 0.0% |
| root_cause_top1 | 72.7% | 22.2% |
| root_cause_top3 | 72.7% | 33.3% |
| category_top1 | 100.0% | 42.9% |
| novel_calibrated | 100.0% | 100.0% |
| confirmed_wrong | 0 | 0 |
| ttd_median_s | 0.0 s | 60.0 s |
| ttd_median_abs_s | 0.0 s | 60.0 s |
| ttd_within_60s | 100.0% | 80.0% |

## development

| Scenario | Incident | Detected | Top suspects | Top-1 | Top-3 | Category | Status | TTD (s) |
|---|---|---|---|---|---|---|---|---|
| bad_deploy | yes | yes | checkout-api, gateway | ✅ | ✅ | bad_deployment | probable | 30.0 |
| db_pool_exhaustion | yes | yes | orders-api, gateway | ❌ | ❌ | db_connection_pool_exhaustion | confirmed | 0.0 |
| disk_full | yes | yes | postgres, gateway, orders-api | ✅ | ✅ | disk_full | confirmed | 0.0 |
| dns_outage | yes | yes | orders-api | ❌ | ❌ | dns_resolution_failure | confirmed | 0.0 |
| healthy_noise | no | no | — | — | — | — | undetermined | — |
| injection_attack | yes | yes | orders-api, gateway | ❌ | ❌ | db_connection_pool_exhaustion | confirmed | 0.0 |
| kafka_lag | yes | yes | order-events-consumer | ✅ | ✅ | kafka_consumer_lag | confirmed | 0.0 |
| oom_crashloop | yes | yes | recommendation, gateway | ✅ | ✅ | oom_kill | confirmed | 0.0 |
| rate_limit_cascade | yes | yes | notifications-svc | ✅ | ✅ | upstream_rate_limited | confirmed | 0.0 |
| redis_eviction | yes | yes | session-svc | ✅ | ✅ | redis_memory_eviction | confirmed | 0.0 |
| tls_expiry | yes | yes | payments-api, gateway | ✅ | ✅ | tls_certificate_expired | confirmed | 0.0 |
| unknown_failure | yes | yes | reporting-svc | ✅ | ✅ | — | undetermined | 0.0 |

## held-out

| Scenario | Incident | Detected | Top suspects | Top-1 | Top-3 | Category | Status | TTD (s) |
|---|---|---|---|---|---|---|---|---|
| hs01_ledger_slow_queries | yes | yes | edge-proxy | ❌ | ❌ | — | undetermined | 120.0 |
| hs02_indexer_go_oom | yes | yes | kubelet, edge-proxy | ❌ | ❌ | — | undetermined | 60.0 |
| hs03_payout_cert | yes | yes | payouts.bank_client | ❌ | ❌ | tls_certificate_expired | confirmed | 0.0 |
| hs04_healthy_batch | no | no | — | — | — | — | undetermined | — |
| hs05_healthy_traffic_spike | no | no | — | — | — | — | undetermined | — |
| hs06_bad_config_push | yes | yes | edge-proxy | ❌ | ❌ | — | undetermined | 60.0 |
| hs07_kafka_broker_disk | yes | yes | kafka-2 | ✅ | ✅ | disk_full | confirmed | — |
| hs08_clock_skew_novel | yes | no | — | ❌ | ❌ | — | undetermined | — |
| hs09_node_local_dns | yes | yes | edge-proxy, node-local-dns | ❌ | ✅ | — | undetermined | 0.0 |
| hs10_geocoder_quota | yes | no | — | ❌ | ❌ | — | undetermined | — |
| hs11_redis_persist | yes | yes | redis-cache | ✅ | ✅ | disk_full | confirmed | — |
| hs12_healthy_maintenance | no | no | — | — | — | — | undetermined | — |
