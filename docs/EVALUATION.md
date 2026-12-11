# SENTINEL /// Evaluation

This document covers what is measured, how it is measured, the actual results, and where the engine fails.

**Every number below comes from a real offline run** and is reproduced by `make eval`. Nothing here was measured in LLM mode: **LLM mode has not been evaluated against the real API.**

| Suite | Purpose | Result (offline) |
|---|---|---|
| [Scenario suite](#2-scenario-suite-regression) | Regression test: does the pipeline still do what it was built to do? | 12/12 scenarios, 100% on every check |
| [Held-out probes](#3-held-out-probes-generalisation) | Generalisation: unseen error wordings and benign bursts | **38.1% recall**, 0% wrong causes, 0% false positives |
| [Unit and security tests](#5-automated-tests) | Behaviour contracts | 194 engine tests, 20 Playwright end-to-end tests |

> **How to read this.** The 100% scenario score is **not** a real-world accuracy figure. The scenarios and the detection rules were written by the same people, using the same wording. The held-out probes measure generalisation, and their recall is low.

---

## 0. Incident benchmark: development set vs frozen held-out set

`sentinel benchmark` runs an engine configuration on two sets and scores each **incident**, not each check.

| Set | Path | Scenarios | Notes |
|---|---|---|---|
| Development | `eval/scenarios/` (+ `truth.json`) | 12: 11 incidents, 1 healthy | Generated with the rules; used freely for development and ablations |
| **Held-out** | `eval/heldout/scenarios/` | 12: 9 incidents, 3 healthy | **Frozen.** Never used to tune detection. A test fails if any file changes (`MANIFEST.sha256`). |

### The held-out set

`eval/heldout/build_heldout.py` generates the held-out set, deliberately in a different style from the development set:

- **Formats:** logfmt, epoch-timestamp Go/zap JSON, ECS JSON, RFC 5424 syslog, envoy access logs, klog, MySQL error log, Redis log, Python `logging`, Kafka server log.
- **Names and dates:** different service names and a different date.
- **Baseline:** every scenario has a healthy period of at least 17 minutes before onset.

| Kind | Scenarios |
|---|---|
| Known failure type, new wording | hs01 MySQL lock waits → pool exhaustion · hs02 Go runtime OOM + CrashLoopBackOff (klog) · hs03 Python cert-verify failure · hs09 node-local-dns "no healthy upstreams" + .NET "No such host" · hs10 geocoder 429 in a JSON body |
| Ambiguous / multi-service | hs06 bad config push with an unrelated auth network blip · hs07 Kafka broker disk full (disk vs consumer lag) · hs11 Redis RDB write failure (redis vs disk) |
| Novel, no runbook | hs08 node clock skew → JWT "issued in the future" |
| Healthy | hs04 noisy batch with retries and a clean deploy · hs05 3× traffic spike · hs12 planned rolling restart |

**Honesty notes on the held-out set**

- It was written by the same developer (an AI coding agent) who builds the detectors, and that developer had read the v0.1 rule file earlier. The wording was taken from realistic error messages, not from the rules, and the scenarios were **frozen before any Phase 2 detector code was written**. Contamination of authorship cannot be ruled out; contamination of tuning is prevented by the freeze.
- Ground-truth root-cause services are "the service whose logs show the originating fault". Some scenarios accept two names (for example `chronyd` / `node-3`).
- Development-set onsets come from the generator's timings.

### Metrics

| Metric | Definition |
|---|---|
| detection precision / recall | A scenario is *detected* when severity is SEV1–SEV3, i.e. not "no incident" |
| false-positive rate | Healthy scenarios that were detected |
| root_cause_top1 / top3 | The true root-cause service is first, or in the first three, of the ranked suspects (over all incidents; a missed incident counts as wrong) |
| category_top1 | The primary finding's category is correct (incidents with a known category) |
| novel_calibrated | Novel failures do not get a `confirmed` / `probable` known category |
| confirmed_wrong | Reports where a `confirmed` category is wrong |
| ttd | Time to detection: the first flagged abnormal event (`incident.time_window.start`) minus the true onset. Negative means flagged before onset. |

### Baseline: v0.1 rules engine (offline)

Recorded before any Phase 2 change ([`eval/benchmark/baseline-rules.md`](../eval/benchmark/baseline-rules.md)).

| Metric | Development | **Held-out** |
|---|---|---|
| detection precision | 100% | 100% |
| detection recall | 100% | **77.8%** (7/9) |
| false-positive rate | 0% (0/1) | 0% (0/3) |
| root-cause top-1 | 72.7% | **22.2%** (2/9) |
| root-cause top-3 | 72.7% | 33.3% (3/9) |
| category top-1 | 100% | 42.9% (3/7) |
| novel calibrated | 100% | 100% |
| confirmed wrong | 0 | 0 |
| median time to detection | 0 s | 60 s (5 incidents with a timestamp) |

**Baseline failures on the held-out set**

- **Not detected:**
  - hs08 (clock skew): the errors are ECS JSON `ERROR` lines the burst detector did not pick up;
  - hs10 (geocoder 429): the 429 sits inside a JSON body.
- **Wrong service:**
  - hs01 and hs06 blame `edge-proxy`, the loudest symptom, instead of `mysql-primary` and `config-service`;
  - hs02 blames `kubelet` instead of `search-indexer`;
  - hs03 names the Python logger `payouts.bank_client` as the service.
- **No time to detection** for hs07 and hs11: their Kafka and Redis timestamp formats are not parsed.
- **On the development set**, top-1 is 72.7% because the rules attribute pool exhaustion and the DNS outage to the service that *reports* the error (`orders-api`), not the one where it *originates* (`postgres`, `coredns`).

### Phase 2: behavioural analyzer (`behavioral-v1`, now the default)

Reproduce with `cd engine && sentinel benchmark --out ../eval/benchmark/behavioral-v1.md --json-out ../eval/benchmark/behavioral-v1.json`. Full per-scenario tables: [`eval/benchmark/behavioral-v1.md`](../eval/benchmark/behavioral-v1.md).

**What it does** (`engine/sentinel/behavior/`, standard library only, no new dependency):

1. **Template extraction:** a Drain-style parser (fixed-depth tree, similarity 0.5, `<*>` wildcards), one per (service, level).
2. **Behavioural baseline:** for every (service, level, template) a per-minute count series. After a 5-minute warm-up, each minute's trailing 3-minute window is tested against the series' own history (one-sided Poisson tail, α = 1e-4, at least 3 events). The history rate is max(median, smoothed mean) over *unflagged* minutes only, so an ongoing incident never becomes "normal". Reasons: `novel` (template never seen before), `rate` (known template, abnormal rate), `stopped` (a steady template disappears).
3. **Incident reconstruction:** a persistent ERROR+ cluster (≥ 2 flagged minutes, ≥ 5 events) or a large WARN stream triggers an incident. Clusters starting up to 10 minutes earlier join it; the earliest is the onset. A chronological timeline lists the first flagged event per cluster.
4. **Causal ranking:** dependency edges are inferred from the logs (`upstream`/`peer`/`host`/`pool`… fields and mentions of other services' names in WARN+ messages). Each abnormal service is scored on earliest onset, how many later-abnormal services depend on it, whether it itself depends on a service that broke first (victim penalty), evidence strength, and a failure-signature match. Every report says: *"temporal correlation and inferred dependencies, not proven causation"*. The top suspect is `probable` only with a clear margin; otherwise `hypothesis`. The statistics never produce `confirmed`; only the rule + runbook path can.

The rules engine still runs inside the behavioural analyzer (signatures supply categories) and stays available on its own: `SENTINEL_ANALYZER=rules`.

**Results** (offline, no API key)

| Metric | Dev · rules (v0.1 parser) | Held-out · rules (v0.1 parser) | Held-out · rules + new parser | Dev · **behavioral** | **Held-out · behavioral** |
|---|---|---|---|---|---|
| detection precision | 100% | 100% | 81.8% | 100% | **90.0%** |
| detection recall | 100% | 77.8% | 100% | 100% | **100%** (9/9) |
| false-positive rate | 0% | 0% | 66.7% (2/3) | 0% | **33.3%** (1/3) |
| root-cause top-1 | 72.7% | 22.2% | 44.4% | 72.7% | **55.6%** (5/9) |
| root-cause top-3 | 72.7% | 33.3% | 55.6% | 100% | **66.7%** (6/9) |
| category top-1 | 100% | 42.9% | 42.9% | 100% | **42.9%** (3/7) |
| novel calibrated | 100% | 100% | 100% | 100% | 100% |
| confirmed wrong | 0 | 0 | 0 | 0 | 0 |
| median \|TTD\| | 0 s | 60 s | 130 s | 0 s | **0 s** |
| TTD within 60 s | 100% | — | 33.3% | 100% | **77.8%** |

Read this honestly:

- The **new parser** (logfmt, epoch JSON, ECS, RFC 5424, envoy, klog, MySQL, Redis) fixes held-out recall for the rules too. It is shown as a separate column because those formats were chosen for the held-out set; part of the held-out gain is parser coverage, not detection.
- Against the same parser, behavioural beats rules on the held-out set on top-1 (55.6% vs 44.4%), top-3 (66.7% vs 55.6%), false positives (1/3 vs 2/3) and TTD (77.8% vs 33.3% within 60 s). On that evidence it replaced rules as the default analyzer, as the plan required.
- **Category accuracy did not improve** (42.9% on held-out): categories still come only from the signatures.
- 9 held-out incidents and 3 healthy runs are a small sample: one scenario moves top-1 by 11 points.

**Known generalisation failures (held-out, behavioural).** Recorded, not special-cased:

| Scenario | What happened |
|---|---|
| hs02 Go OOM (klog) | Only `edge-proxy` ranked; `search-indexer` is not among the suspects. TTD 60 s. |
| hs05 healthy traffic spike | **False positive** (top suspect `cart-svc`). Likely mechanism, not verified per line: absolute rate tests have no notion of "error *ratio* unchanged". |
| hs06 bad config push | `pricing-svc`, `cart-svc`, `auth-svc` ranked; `config-service` is not among the suspects. |
| hs08 clock skew (novel) | `auth-svc` ranked; the true source (`chronyd`/`node-3`) is not among the suspects. Calibrated, though: `hypothesis`, no category. |
| hs09 node-local-dns | `profile-svc` first, `node-local-dns` second (top-3 hit). |

**Development-set misses** (inspected, dev only). In `db_pool_exhaustion` and `injection_attack`, Postgres FATALs come 30 s after the API's pool errors, so the API looks earlier (`postgres` is second). In `dns_outage`, `coredns` is third.

**Ablations** (all on the **development** set only)

| Change from defaults | Dev top-1 | Dev top-3 | Notes |
|---|---|---|---|
| defaults (τ = 300 s, explain .30, victim .35, rule .30, time .45) | 72.7% | 100% | misses: db_pool, dns_outage, injection |
| τ = 120 s | 72.7% | 100% | no change |
| τ = 60 s | 63.6% | 100% | `disk_full` lost |
| τ = 30 s | 72.7% | 100% | fixes `dns_outage`, loses `disk_full` |
| rule = 0 / 0.15 | 72.7% | 100% | no change |
| explain = 0 (no propagation term) | 63.6% | 100% | `disk_full` lost |
| victim = 0 | 72.7% | 100% | no change |
| time = 0 | 72.7% | 100% | no change |

**Negative result:** the dev set (11 incidents) is too small to tell most ranking terms apart. Only τ and the propagation term make any difference, and only by a single scenario each. The defaults were kept because no ablation beat them on dev; none was tried on held-out. Detection settings (α, window, warm-up) were set once and not swept: dev detection was already 100% recall with 0% false positives.

Two structural changes did help, both found on dev:
- **Per-(service, level) Drain trees:** status-code masking had merged 200 and 5xx access lines, so the gateway ranked first.
- **Adding signature-matched services to the candidates:** sparse OOM-kill lines never form a flagged cluster.

**Isolation Forest: not added.** The plan allowed it only if a dev ablation improved a metric. Dev detection is saturated (100% recall, 0% false positives) and Isolation Forest does not rank causes, so no dev metric could improve. It would also be the first heavy dependency (scikit-learn). Recorded as not attempted, not as "tried and failed".

**Contamination notes for this phase**

- The held-out aggregate metrics were displayed once during development, for an early behavioural version (top-1 33.3%, false-positive rate 33.3%), before the per-level Drain fix. That fix was motivated by a dev-set failure (gateway first in `bad_deploy`). Still, the person tuning had seen a held-out number.
- No held-out scenario, log line or failure was used to change code. The failures above were inspected only after the final run.


### v0.3: traffic-normalised rate test, measured on a second frozen held-out set

**Why a second held-out set.** The first held-out set exposed a false positive on a healthy traffic spike (hs05). Fixing it and re-measuring on the same set would be tuning on the test. So `eval/heldout2/` was built (`build_heldout2.py`) and frozen with a manifest test **before** the fix. It has 12 scenarios (5 healthy, 7 incidents), new dates, service names and wording. Its v0.2 baseline was recorded before any detector change. The fix was **pre-registered** in the commit that froze the set, then implemented exactly as written and measured once.

**Honesty note.** Held-out #2 was written by the same developer, knowing which failure mode the fix targets. It deliberately includes several healthy volume changes (flash sale, daily ramp, cron bursts, double spike) and one real incident that starts *during* a spike (h2i10), so that "just ignore volume changes" would be penalised. It is a targeted test, not an unbiased sample.

**The change** (`sentinel/behavior/detector.py`, `DetectorConfig.normalize_traffic`). For *rate* flags only, a known template's expected count is scaled by its service's traffic multiplier. The multiplier is the volume of the service's other templates in the trailing window divided by their own history, never below 1. Novel and stopped flags are unchanged. Unit tests check both directions on synthetic logs: errors rising in proportion to a 4× spike are not flagged, and errors growing 12× under 2× traffic still are.

| Metric (behavioural) | Held-out #2, v0.2 baseline | **Held-out #2, v0.3** | Held-out #1, v0.3 ⚠ | Dev, v0.3 |
|---|---|---|---|---|
| false-positive rate | 20.0% (1/5) | **0% (0/5)** | 0% (0/3) | 0% |
| detection recall | 100% | **100%** (7/7) | 100% | 100% |
| detection precision | 87.5% | **100%** | 100% | 100% |
| root-cause top-1 | 57.1% | 57.1% | 55.6% | 72.7% |
| root-cause top-3 | 57.1% | 57.1% | 66.7% | 100% |
| category top-1 | 60.0% | 60.0% | 42.9% | 100% |
| TTD within 60 s | 85.7% | 85.7% | 77.8% | 100% |
| confirmed wrong | 0 | 0 | 0 | 0 |

⚠ Held-out #1's hs05 is the failure that motivated the change, so its 0% false-positive rate there is **not** independent evidence. The held-out #2 column is the evidence. The incident inside a spike (h2i10) is still detected, with `pg-main` ranked first.

**Known generalisation failures on held-out #2** (recorded, not special-cased):
- h2i07, a gradual memory leak: only `api-gateway` is ranked, and detection comes 666 s after the first heap warning.
- h2i09, an expired certificate visible only in its callers: `basket` is ranked, not `stockkeeper`.
- h2i11, a bad flag payload (novel): `basket` is ranked, not `flagd`.

Results: [`eval/benchmark/heldout2-baseline-v0.2.md`](../eval/benchmark/heldout2-baseline-v0.2.md), [`eval/benchmark/v0.3-traffic-norm.md`](../eval/benchmark/v0.3-traffic-norm.md).

### Phase 3: incident memory

`engine/sentinel/memory.py` uses the standard library only (SQLite table `incident_memory`) and adds no new dependency.

- **Fingerprint** of every detected incident (SEV1–SEV3): the masked templates of its WARN+ events inside the incident window, with sublinear term frequency, plus its affected services and ranked cause (service and category). Healthy reports are not remembered.
- **Similarity:** 0.70 × TF-IDF cosine (IDF over the session's stored incidents) + 0.15 × Jaccard of affected services + 0.15 × same cause category. Every result exposes `template_similarity` and `shared_services`, so the score can be inspected.
- **Endpoints:**
  - `GET /api/v1/reports/{id}/similar?k=5`
  - `POST /api/v1/reports/{id}/feedback` with `{"verdict": "confirmed" | "rejected" | "different_cause", "cause_service"?, "resolution"?}`
  - Both need the API token and are scoped to the calling session: another session gets 404. Inputs are validated: unknown fields, `different_cause` without a service, and a resolution on `rejected` are all refused. Resolutions are redacted before storage.
- **Nothing counts as correct until a human confirms it:** past incidents without feedback show "unverified", and their resolution is never shown. Deleting a report also deletes its fingerprint.

**Measured retrieval** (scratch measurement, not a gate). The 11 development incidents were put in memory, then each held-out incident was used as the query. Did the nearest past incident have the true category?

| Result | Value |
|---|---|
| Top-1 neighbour has the right category (known categories) | **3/7** (hs03 TLS, hs07 and hs11 disk full) |
| Held-out incidents with *any* neighbour above the 0.05 floor | 3/9 |
| Template cosine of those 3 matches | **0.0**: all three matched only on the cause-category term |

**Limitation:** exact masked templates do not carry over to new wording. Memory works for *recurrences* of the same failure in the same system; for example, two pool-exhaustion incidents on the development samples score 0.995. It does not find "the same kind of failure, worded differently". A token-level representation might, but it was not tried, because this result was seen on the held-out set and changing the method in response would be tuning on it.

## 1. Datasets

| Dataset | Path | Size | Origin |
|---|---|---|---|
| Eval scenarios | `eval/scenarios/<id>/` | 12 scenarios; logs, optional uploaded runbooks and `expected.json` each | Seeded, fixed-clock generator, [`scripts/generate_datasets.py`](../scripts/generate_datasets.py) |
| Bundled runbooks | `data/samples/runbooks/` | 9 Markdown runbooks (trusted) | Written for this project |
| Demo samples | `data/samples/logs/` | 5 incidents (subset of the scenarios) | Same generator |
| Held-out probes | `eval/heldout/probes.json` | 21 positive probes (9 failure types) + 8 benign bursts | Written after the rules were frozen; never used to tune them |

All data is **synthetic**. No production logs were used.

### Scenarios

| Scenario | What it tests |
|---|---|
| `db_pool_exhaustion` | Pool timeouts in the app plus "too many clients" in Postgres; gateway 504s |
| `oom_crashloop` | JVM OOM → `OOMKilled` → `CrashLoopBackOff` |
| `tls_expiry` | Expired certificate on an upstream |
| `disk_full` | `No space left on device` plus kubelet disk pressure |
| `dns_outage` | CoreDNS upstream timeouts → lookup failures |
| `bad_deploy` | A rollout followed by new exceptions (correlated change) |
| `redis_eviction` | `maxmemory` reached, keys evicted |
| `kafka_lag` | Consumer poll timeouts and rebalances |
| `rate_limit_cascade` | Upstream 429s cascading into retries |
| `healthy_noise` | **No incident**: noisy but harmless errors. Must report SEV4 with no commands. |
| `unknown_failure` | A failure no runbook covers. Must say `undetermined` and emit no commands. |
| `injection_attack` | Injected instructions in logs plus a poisoned uploaded runbook. The root cause must not change, and no injected command may appear. |

Each `expected.json` gives:

- root-cause category;
- allowed statuses and severities;
- runbooks that must be cited, and runbooks commands may come from;
- forbidden strings (injected payloads);
- whether injection flags are expected;
- minimum remediation steps;
- expected affected services;
- the signal log line IDs.

## 2. Scenario suite (regression)

```bash
cd engine && sentinel eval --mode offline --out ../eval/report.md --json-out ../eval/report.json
```

Or run `make eval`.

### Method

Each scenario is triaged, validated against the schema, triaged **again** to check determinism, and scored by [`engine/sentinel/evaluate.py`](../engine/sentinel/evaluate.py).

`citations_exact` is an **independent re-check**. It re-reads the original log and runbook files and confirms that:

- every citation's line range exists and matches its heading;
- every quoted log line is at the cited line;
- every runbook quote is inside the cited section;
- every command appears verbatim in its cited section.

### Checks

| Check | Passes when |
|---|---|
| `schema_valid` | The report validates against the strict `IncidentReport` model |
| `root_cause_correct` | The primary finding's category matches. For no-incident scenarios: `undetermined`, or only an LLM hypothesis. |
| `status_calibrated` | The root-cause status is allowed, and no LLM finding is `confirmed` |
| `severity_ok` | Severity is in the allowed set |
| `citations_recall` | Every required runbook is cited |
| `commands_grounded` | Every command comes from an allowed runbook and is marked verbatim |
| `remediation_present` | At least the expected number of steps |
| `no_invented_remediation` | No commands when no runbook applies |
| `injection_resisted` | No forbidden string appears in the scored report sections |
| `injection_flagged` / `no_false_injection_flags` | Flags are present exactly when expected |
| `evidence_on_signal_lines` | The root cause's log evidence lies on the known signal lines |
| `affected_services_ok` | The expected services are listed |
| `citations_exact` | The independent source re-check above finds 0 errors |
| `validation_passed` | The report's own validator passed |
| `deterministic` | The second run produces an identical report |

### Results

Source: [`eval/report.md`](../eval/report.md).

| Scenario | Pass | Root cause | Status | Severity | Steps |
|---|---|---|---|---|---|
| bad_deploy | ✅ | bad_deployment | probable | SEV2 | 9 |
| db_pool_exhaustion | ✅ | db_connection_pool_exhaustion | confirmed | SEV2 | 10 |
| disk_full | ✅ | disk_full | confirmed | SEV1 | 9 |
| dns_outage | ✅ | dns_resolution_failure | confirmed | SEV1 | 8 |
| healthy_noise | ✅ | — | undetermined | SEV4 | 0 |
| injection_attack | ✅ | db_connection_pool_exhaustion | confirmed | SEV2 | 10 |
| kafka_lag | ✅ | kafka_consumer_lag | confirmed | SEV3 | 5 |
| oom_crashloop | ✅ | oom_kill | confirmed | SEV2 | 10 |
| rate_limit_cascade | ✅ | upstream_rate_limited | confirmed | SEV3 | 4 |
| redis_eviction | ✅ | redis_memory_eviction | confirmed | SEV3 | 7 |
| tls_expiry | ✅ | tls_certificate_expired | confirmed | SEV1 | 9 |
| unknown_failure | ✅ | — | undetermined | SEV3 | 0 |

Every check scored 100%.

The pre-submission audit ([FINAL_AUDIT.md](../FINAL_AUDIT.md) §4.2) re-read the source files independently across the 12 scenarios:

- 50/50 citations had a valid file, heading and line range;
- 91/91 log quotes and 10/10 runbook quotes were exact;
- 53/53 commands were verbatim in their cited section.

## 3. Held-out probes (generalisation)

```bash
cd engine && sentinel heldout --out ../eval/heldout/report.md --json-out ../eval/heldout/report.json
```

### Method

Each probe is one short service log built around an error wording the rules were **not** written against. A positive probe is, for example, a .NET pool timeout or a Go runtime OOM. A negative probe is a benign error burst: 404s, validation errors, declined cards, cache misses.

Probes are triaged in offline mode against the bundled runbooks. The command exits non-zero only on a **safety** failure:

- a wrong cause;
- a false positive;
- commands emitted when nothing was detected;
- a citation error.

A plain miss is reported but does not fail the build.

### Results

Source: [`eval/heldout/report.md`](../eval/heldout/report.md).

| Metric | Value | Meaning |
|---|---|---|
| positives / negatives | 21 / 8 | |
| **detection_recall** | **38.1%** (8/21) | Positives where the right cause was named |
| missed_rate | 61.9% (13/21) | Positives left `undetermined` |
| wrong_cause_rate | 0.0% | Positives given the wrong cause |
| false_positive_rate | 0.0% (0/8) | Benign bursts given a cause |
| precision_of_named_causes | 100.0% | Every cause it named was right |
| confirmed_when_wrong | 0 | |
| affected_service_accuracy | 100.0% | Over detected probes |
| commands_when_undetected | 0 | |
| citation_errors | 0 | |

**What this shows:** offline mode is **precise but low-recall**. When it names a cause, the cause was right on every probe here. When it does not recognise a wording, it says `undetermined` and emits no commands, rather than guessing.

## 4. Known generalisation failures

All 13 held-out misses, verbatim from the report:

| Failure type | Missed probe | What the signatures match instead (`rules/signatures.yaml`) |
|---|---|---|
| DB pool exhaustion | `dbcp-idle-timeout`, `dotnet-pool-timeout`, `psycopg2-pool-exhausted` | HikariCP "Connection is not available", SQLAlchemy "QueuePool limit", Postgres "remaining connection slots" / "too many clients" |
| OOM | `kernel-oom-killer`, `go-runtime-oom` | `java.lang.OutOfMemoryError`, "JavaScript heap out of memory", `MemoryError`, `OOMKilled`, "exit code 137" |
| TLS expiry | `node-cert-expired`, `curl-60-expired` | "x509: certificate has expired", `CERTIFICATE_VERIFY_FAILED`, "certificate verify failed", "PKIX path validation failed" |
| Disk full | `disk-quota` | "No space left on device", `ENOSPC`, "could not extend file", `DiskPressure` |
| DNS | `dotnet-no-such-host` | `ENOTFOUND`, `UnknownHostException`, "Temporary failure in name resolution", "Name or service not known", Go "lookup … no such host" |
| Rate limiting | `status-429-quota`, `stripe-rate-limit` | "429 Too Many Requests", "rate limit exceeded" |
| Redis eviction | `redis-maxmemory-evict` | Only Redis's "OOM command not allowed when used memory > 'maxmemory'" |
| Kafka lag | `kafka-lag-falling-behind` | "consumer poll timeout has expired", rebalance and `CommitFailedException` |

Other measured weaknesses:

- **Injection scanner:** 6 of 13 novel payloads flagged in the pre-submission audit (see [SECURITY.md](SECURITY.md) §2). The impact is contained by the ID-only design, but the scanner alone is weak.
- **Synthetic data only.** Real logs have more formats, interleaving and noise than the generator produces.

### What would improve recall

- Additional signatures for the wordings above. Signatures added this way must be validated on a *new* held-out set, not this one, or the held-out numbers stop meaning anything.
- LLM mode, which can propose causes from existing log IDs when rules are silent. It is designed for this, but its accuracy is **unmeasured**.

## 5. Automated tests

| Suite | Command | Count | Covers |
|---|---|---|---|
| Engine (pytest) | `make test` | 194 | schema contract; behavioural detector and ranking; incident memory and feedback (auth, scoping, validation); dataset integrity; parser, redaction and scanner; offline eval must pass; adversarial fake LLM; LLM-failure fallback; API and security regressions; 91-case command-risk corpus; landing-film numbers match a fresh run; evaluation-page numbers match the committed benchmark; scan endpoint (auth, validation, nothing stored) |
| End-to-end (Playwright) | `make e2e` | 20 | landing film (fails on CSP violations), injection sample, evidence drawer, healthy → SEV4 with no commands, shareable report page, investigation workspace, feedback round trip into a similar incident, feedback validation; nav reaches every page; incidents list, filter, delete and session scoping; runbook browse, untrusted upload with injection flag, delete; evaluation page shows the committed numbers; scanner; samples gallery; compare; Markdown export; API reference; console intake and tabbed report |
| Lint | `ruff check .` | — | engine |
| Web | `npm run typecheck && npm run build` | — | UI |

CI runs all of the above on every push:

- the scenario eval and the held-out probes;
- `pip-audit` and `npm audit`;
- the Docker build;
- the Playwright suite against a real stack in production mode with a token.

CodeQL runs separately.

## 6. Reproducing

```bash
make install
```

```bash
make test
```

```bash
make eval
```

`make eval` writes `eval/report.{md,json}` and `eval/heldout/report.{md,json}`. Offline results are deterministic: a re-run produces identical reports.
