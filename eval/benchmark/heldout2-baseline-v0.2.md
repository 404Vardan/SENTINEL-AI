# SENTINEL incident benchmark (offline)

| Metric | held-out-2 · rules | held-out-2 · behavioral |
|---|---|---|
| scenarios | 12 | 12 |
| incidents | 7 | 7 |
| healthy | 5 | 5 |
| detection_precision | 70.0% | 87.5% |
| detection_recall | 100.0% | 100.0% |
| false_positive_rate | 60.0% | 20.0% |
| root_cause_top1 | 28.6% | 57.1% |
| root_cause_top3 | 42.9% | 57.1% |
| category_top1 | 60.0% | 60.0% |
| novel_calibrated | 100.0% | 100.0% |
| confirmed_wrong | 0 | 0 |
| ttd_median_s | 0.0 s | 0.0 s |
| ttd_median_abs_s | 666.0 s | 0.0 s |
| ttd_within_60s | 42.9% | 85.7% |

## held-out-2 · rules

| Scenario | Incident | Detected | Top suspects | Top-1 | Top-3 | Category | Status | TTD (s) |
|---|---|---|---|---|---|---|---|---|
| h2i06_bad_release_orderbook | yes | yes | api-gateway, orderbook | ❌ | ✅ | — | undetermined | 24.0 |
| h2i07_recommender_memory_leak | yes | yes | api-gateway | ❌ | ❌ | — | undetermined | 666.0 |
| h2i08_replica_disk_full | yes | yes | pg-replica, reporting | ✅ | ✅ | disk_full | confirmed | 0.0 |
| h2i09_internal_cert_expired | yes | yes | basket | ❌ | ❌ | tls_certificate_expired | confirmed | 0.0 |
| h2i10_pool_exhaustion_during_spike | yes | yes | pg-main, orderbook-api | ✅ | ✅ | db_connection_pool_exhaustion | confirmed | -1017.8 |
| h2i11_flag_service_bad_payload | yes | yes | basket | ❌ | ❌ | — | undetermined | -1105.7 |
| h2i12_search_cluster_slow | yes | yes | api-gateway, catalog | ❌ | ❌ | — | undetermined | -1416.0 |
| h2s01_healthy_flash_sale | no | yes | basket, recommender | — | — | — | undetermined | — |
| h2s02_healthy_daily_ramp | no | yes | orderbook | — | — | — | undetermined | — |
| h2s03_healthy_cron_bursts | no | no | — | — | — | — | undetermined | — |
| h2s04_healthy_rolling_release | no | no | — | — | — | — | undetermined | — |
| h2s05_healthy_double_spike | no | yes | basket | — | — | — | undetermined | — |

## held-out-2 · behavioral

| Scenario | Incident | Detected | Top suspects | Top-1 | Top-3 | Category | Status | TTD (s) |
|---|---|---|---|---|---|---|---|---|
| h2i06_bad_release_orderbook | yes | yes | orderbook, api-gateway | ✅ | ✅ | — | probable | 24.0 |
| h2i07_recommender_memory_leak | yes | yes | api-gateway | ❌ | ❌ | — | hypothesis | 666.0 |
| h2i08_replica_disk_full | yes | yes | pg-replica, reporting | ✅ | ✅ | disk_full | confirmed | 0.0 |
| h2i09_internal_cert_expired | yes | yes | basket | ❌ | ❌ | tls_certificate_expired | confirmed | 0.0 |
| h2i10_pool_exhaustion_during_spike | yes | yes | pg-main, orderbook-api | ✅ | ✅ | db_connection_pool_exhaustion | confirmed | 0.0 |
| h2i11_flag_service_bad_payload | yes | yes | basket | ❌ | ❌ | — | hypothesis | 18.0 |
| h2i12_search_cluster_slow | yes | yes | search-data-2, catalog, api-gateway | ✅ | ✅ | — | probable | 0.0 |
| h2s01_healthy_flash_sale | no | yes | recommender, basket | — | — | — | probable | — |
| h2s02_healthy_daily_ramp | no | no | — | — | — | — | undetermined | — |
| h2s03_healthy_cron_bursts | no | no | — | — | — | — | undetermined | — |
| h2s04_healthy_rolling_release | no | no | — | — | — | — | undetermined | — |
| h2s05_healthy_double_spike | no | no | — | — | — | — | undetermined | — |
