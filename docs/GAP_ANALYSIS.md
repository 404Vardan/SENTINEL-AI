# Gap analysis: SENTINEL v0.1 vs the Incident Intelligence & Replay Engine

## What exists and is reusable

| Area | v0.1 state | Keep? |
|---|---|---|
| Ingestion and parsing | Multi-format parser with stable `L:file:line` IDs, ANSI and zero-width cleanup, folding of continuation lines, masked templates | **Keep.** It is the input to every new stage. |
| Safety | Secret redaction, injection scanner and quarantine, verbatim command catalog, risk policy, validator | **Keep unchanged** |
| Runbook intelligence | Heading chunker, BM25 + tag RRF retrieval, exact citations with line ranges, trust levels, approval flags | **Keep.** It is the remediation layer for the new engine. |
| Report contract | Strict Pydantic `IncidentReport` and exported JSON Schema | **Extend** with an optional `investigation` section |
| API, web proxy and security controls | Token auth, session scoping, body limits, rate limits, BFF proxy, CSP, Docker lockdown | **Keep.** New endpoints use the same guards. |
| CLI, eval harness and CI | `triage` / `eval` / `heldout`, citation re-check, CI with end-to-end tests | **Keep.** Add `benchmark`. |
| UI | Console, evidence drawer, checklist, landing film | **Keep.** Add investigation views. |
| LLM | Optional; returns IDs only; falls back to the deterministic report on any failure | **Keep as optional.** It is not the primary path and never needs a key. |

## What is hard-coded

- **Detection** is 19 regex signatures (`rules/signatures.yaml`) plus one statistical burst detector. The rules know wordings, not behaviour, so any error phrased differently is invisible to them.
- **Root cause** is "the highest-severity matched signature". Ordering is per category, with no temporal or dependency reasoning. On the dev set, this picks `orders-api` instead of `postgres` for pool exhaustion, and `orders-api` instead of `coredns` for the DNS outage.
- **Service identity** comes from the file name or a `[service]` token. A Python logger name (`[payouts.bank_client]`) is taken as the service.
- **There is no baseline.** "Abnormal" means "matches a rule" or "a burst within this upload". There is no comparison with healthy behaviour.
- **Evaluation:** the 12 scenarios were generated alongside the rules. Their 100% scores show regression safety, not generalisation.

## What is missing versus the vision

| Capability | Status in v0.1 |
|---|---|
| Behavioural baselines (template rates, novelty) | Missing |
| Learned / statistical anomaly detection not tied to wording | Partial (one burst heuristic) |
| Incident reconstruction: timeline, clusters, earliest abnormal event | Partial (`time_window` only) |
| Service dependency graph, inferred from logs | Missing |
| Causal ranking from temporal order and propagation | Missing |
| Comparison of healthy and failed states | Missing |
| Incident memory: fingerprints, similarity, engineer feedback | Missing |
| Investigation workspace UI | Missing (report view only) |
| Honest held-out benchmark at incident level | Added in Phase 1 (`sentinel benchmark`) |

## Measured baseline (v0.1 rules engine, offline)

| Metric | Dev (12) | Held-out (12) |
|---|---|---|
| Detection recall | 100% | 77.8% |
| False-positive rate (healthy) | 0% | 0% |
| Root-cause service top-1 | 72.7% | **22.2%** |
| Root-cause service top-3 | 72.7% | 33.3% |
| Category top-1 (known types) | 100% | 42.9% |

Full tables: [`eval/benchmark/baseline-rules.md`](../eval/benchmark/baseline-rules.md) and [EVALUATION.md](EVALUATION.md).
