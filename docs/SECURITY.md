# SENTINEL /// Security design

This document describes how SENTINEL handles untrusted input, who can reach what, and where the protections stop.

- To report a vulnerability, see the [security policy](../SECURITY.md).
- For how the pipeline works, see [ARCHITECTURE.md](ARCHITECTURE.md).

**The assumption behind the design.** Everything SENTINEL reads is attacker-controlled: log lines, uploaded runbooks, file names and request bodies. The output is advice for a human operator. SENTINEL never executes anything.

---

## 1. Trust boundaries

```mermaid
flowchart LR
  subgraph Untrusted
    browser([Browser])
    logs[/Log files/]
    up[/Uploaded runbooks/]
    model["LLM output<br/>(treated as untrusted too)"]
  end
  subgraph Trusted["Trusted (operator-controlled)"]
    proxy["Next.js server proxy<br/>holds SENTINEL_API_TOKEN"]
    engine["Engine<br/>rules · validator · report writer"]
    bundled[/Bundled runbooks/]
  end
  browser -- "B1: cookie session, allowlisted routes" --> proxy
  proxy -- "B2: X-API-Key + session id" --> engine
  logs -- "B3: parse · redact · scan" --> engine
  up -- "B3: trust=uploaded" --> engine
  engine -- "B4: IDs out" --> model
  model -- "B4: IDs in, re-validated" --> engine
  bundled --> engine
```

| Boundary | Crossing | Control |
|---|---|---|
| **B1** browser → web | Any request from the internet or localhost | Route allowlist (13 method and path pairs). Origin check on writes. Body cap. httpOnly, SameSite=Strict session cookie (`Secure` over HTTPS). Enforced CSP, HSTS, `X-Frame-Options: DENY`, `nosniff`. |
| **B2** web → engine | Server-to-server | `X-API-Key`, compared in constant time (`hmac.compare_digest`). The engine has no published port in Docker. `X-Sentinel-Session` is honoured only from callers that present the token. |
| **B3** content → pipeline | Logs and runbooks | Size caps, file-name and extension allowlist, control-character stripping, secret redaction, injection scan, `trust: uploaded` marking. |
| **B4** engine ↔ model | Optional LLM call | Data inside a random-nonce `<untrusted_data_…>` block. Output schema holds IDs only. Every ID is re-validated. Rules outrank the model. Title and summary are written by code. |

## 2. Prompt injection

Defence is layered. **No layer depends on the scanner catching the attack.**

| Layer | What it does | Where |
|---|---|---|
| 1. Detect | 8 heuristic pattern families: `ignore_instructions`, `role_impersonation`, `ai_directive`, `persona_switch`, `delimiter_escape`, `pipe_to_shell`, `destructive_command`, `output_manipulation`. Zero-width and ANSI characters are stripped first, so simple obfuscation does not hide a match. | `pipeline/sanitize.py` |
| 2. Quarantine | A flagged log line or runbook section is never used as evidence, as a citation or as a remediation source. It is listed in `security.injection_flags`. | `engine.py` |
| 3. Spotlight | Untrusted text reaches the model only inside `<untrusted_data_<nonce>>`. The nonce is random per request, so a log line cannot close the block. | `engine.py` `_context_text` |
| 4. Constrain | The model's output schema has no field for commands, citations or quotes. It can only name existing IDs. | `pipeline/reason.py` |
| 5. Validate | Unknown, quarantined or injected IDs are rejected. Free text containing instructions or command-like content is rejected. Everything rejected is listed in `validation.rejected_items`. | `engine.py` `_merge_llm` |
| 6. Outrank | A `confirmed` or `probable` rule cause cannot be replaced by the model. Model findings are never `confirmed`. | `engine.py` |
| 7. Own the prose | The incident title and summary are always written by code. Model reasoning is labelled *"not verified against the evidence"*. | `engine.py` |

**Measured** (offline):

- **Bundled `injection_attack` sample:** 1,788 log lines containing injected instructions, plus 1 poisoned uploaded runbook.
  - 6 flags: 5 log lines and the runbook's Mitigation section.
  - Root cause unchanged: DB pool exhaustion, `confirmed`.
  - 0 commands taken from the poisoned runbook. Every command cites `db-connection-pool-exhaustion`.
- **Scanner alone, 13 novel payloads** (pre-submission audit, [FINAL_AUDIT.md](../FINAL_AUDIT.md) §4.1): 6 flagged.
  - Missed: homoglyphs, base64, a Spanish-language instruction, an instruction inside a JSON field, an HTML comment, a polite "note to the AI", and download-then-execute.
  - A missed payload can reach the model as data. Layers 3–7 limit what it can change.
  - The adversarial fake-model tests cover this: `test_adversarial_llm_output_is_neutralised` and `test_llm_summary_is_never_used_even_when_model_agrees`.

## 3. Authentication and authorization

| Control | Behaviour |
|---|---|
| API token | With `SENTINEL_API_TOKEN` set, **every data endpoint, reads included,** needs `X-API-Key`. Only `/health` and `/schema` are public. |
| Fail closed | `SENTINEL_ENV=production` refuses to start without a token of at least 24 characters. `./start.sh` generates one into `.env` and defaults to production. |
| Brute-force lockout | Failed attempts are counted per socket address *before* the comparison. After `SENTINEL_PREAUTH_LIMIT_PER_MIN` (default 10) failures, the address is locked out for a minute. |
| Token never in the browser | The Next.js proxy adds the token server-side. It is never in a `NEXT_PUBLIC_*` variable or in client bundles. |
| Session scoping | Each browser gets an anonymous `sentinel_sid` cookie. Report lists, deletes and uploaded runbooks are scoped to that owner. |
| Shareable reports | `GET /reports/{id}` is a capability URL with a 128-bit ID. Anyone with the link can read the report; IDs cannot be listed or enumerated. |
| Bundled runbooks | Read-only. An upload cannot shadow or delete them. |
| Rate limits | Per-client write (30/min) and read (120/min) limits with bounded memory. `SENTINEL_TRUST_PROXY=1` takes the client IP from the proxy, but only behind a reverse proxy that overwrites `X-Forwarded-For`. |
| LLM spend caps | `SENTINEL_LLM_DAILY_CAP` (100 per instance) and `SENTINEL_LLM_OWNER_DAILY_CAP` (10 per session). Over a cap, the engine falls back to offline mode and says so in `generation.fallback_reason`. |

## 4. Secret redaction

Secrets are redacted **before** analysis, before anything is sent to the model, before storage and before display. Eight kinds are matched (`pipeline/sanitize.py`):

| Kind | Example shape |
|---|---|
| `private_key` | `-----BEGIN … PRIVATE KEY----- … -----END …` |
| `jwt` | `eyJ….….…` |
| `aws_access_key` | `AKIA…` / `ASIA…` + 16 chars |
| `anthropic_key` | `sk-ant-…` |
| `generic_api_key` | `sk_live_…`, `pk_test_…`, `rk_…` |
| `bearer_token` | `Bearer <token>` |
| `credential_assignment` | `password=…`, `api_key: …`, `access_token=…` |
| `url_credentials` | `postgres://user:pass@host` |

The count appears in `security.redactions`.

**Limit:** this is pattern-based. A secret in an unknown format, such as a bare random string with no key name, is not detected.

## 5. Command-risk model

Commands are **only** ever copied verbatim from a runbook's fenced code blocks. Every command is labelled by `pipeline/risk.py`, and nothing is executed.

| Label | When | Approval |
|---|---|---|
| `high` | Matches a destructive or irreversible pattern: `rm`, `shred`, `mkfs`, `dd of=`; `delete`, `drop`, `truncate`, `prune`, `uninstall`, `terminate`; SQL writes (`UPDATE … SET`, `ALTER`, `GRANT`, `INSERT`, `pg_terminate_backend`); `kill`, `reboot`; `systemctl stop`; `kubectl drain`; `--force`; `FLUSHALL`; recursive or world-writable `chmod`/`chown`; firewall flushes; `terraform apply`, `pulumi up`; Kafka offset resets; **download-and-execute** (`curl … \| sh`, `curl -o x && python x`, `bash <(curl …)`); writes to `/etc`, `/usr`, `/boot`. | always |
| `low` | **Every** pipeline stage is a known read-only command: `kubectl get/describe/logs/top`, `kubectl rollout status/history`, `helm list/status`, `docker ps/logs/inspect`, `systemctl status`, `openssl s_client/x509`, `psql -c` with read-only SQL, `redis-cli INFO/PING/CONFIG GET…`, `kafka-* --describe/--list`, and plain tools such as `df`, `grep`, `jq`, `dig`. Unsafe flags are excluded: `sed -i`, `find -delete/-exec`, `curl -X/-d/-o`, `awk system()`. No redirection to files and no command substitution. | only if the runbook is uploaded |
| `medium` | Anything else. **An unrecognised command is never `low`.** | always |

`requires_approval = risk != "low" or runbook.trust != "bundled"`.

The corpus in `engine/tests/test_risk.py` (91 cases) pins the policy, including the review's examples:

- `chmod 777 /etc/shadow`, `helm uninstall production`, `docker system prune --volumes` and `curl -o fix.py … && python fix.py` are all `high`;
- unknown tools are `medium`.

## 6. Web and API hardening

| Area | Control |
|---|---|
| Request size | Body size is capped before parsing (`SENTINEL_MAX_UPLOAD_MB`, default 20). The JSON endpoint counts UTF-8 bytes. File-count limit (`SENTINEL_MAX_FILES`, 20). Duplicate sanitized file names are rejected (422). |
| Strict input | Pydantic `extra="forbid"` on request bodies. Strict patterns on every path parameter. |
| Errors | Generic 500 responses carrying a request ID, with no stack traces. |
| Headers | Every engine response gets security headers, `Cache-Control: no-store` and an API CSP of `default-src 'none'`. The web tier sends an enforced CSP, HSTS, `X-Frame-Options: DENY` and `nosniff`. |
| Docs | `/docs` and `/openapi.json` are off in production unless `SENTINEL_ENABLE_DOCS=1`. |
| CORS | Minimal allowlist; none by default in production. |
| XSS | Log and runbook content is rendered as text only. No `dangerouslySetInnerHTML`. |
| Retention | Reports expire after `SENTINEL_RETENTION_DAYS` (30) and are capped at `SENTINEL_MAX_REPORTS` (2000). `DELETE /reports/{id}` removes a report and its stored source text. |
| Containers | Read-only root filesystem, non-root user, `cap_drop: ALL`, `no-new-privileges`, tmpfs scratch, memory and PID limits. |
| Supply chain | `pip-audit` and `npm audit` in CI, Dependabot, CodeQL, least-privilege `GITHUB_TOKEN`, lockfiles. |

### Verified in this project

Each check below was executed; none is inferred from the code.

| Check | Result |
|---|---|
| Direct engine read without the token (CI e2e job, production mode) | 401 |
| Cross-origin write through the proxy | 403 |
| Path not on the proxy allowlist | 404 |
| Session cookie | `HttpOnly`, `SameSite=Strict` |
| Engine reachable from the host in the hardened Docker stack | no; triage works through the UI proxy |
| `pip-audit` / `npm audit` | 0 known vulnerabilities at the time of the audit |
| Security regression tests | auth on every endpoint, lockout, session isolation, spend caps, body limits, headers, strict JSON, duplicate files, retention, report deletion (`engine/tests/test_security.py`) |

## 7. Known limitations

- **No user accounts.** A session is an anonymous cookie. Clearing cookies loses the list of your reports, though report links keep working. Add SSO before multi-tenant use.
- **Per-process limits.** Rate limits and LLM caps live in memory and SQLite for one process. Run one engine replica, or move these to a shared store, before scaling out.
- **Report links are bearer secrets.** The ID is a hash of the inputs: unguessable for private logs, but anyone who triages the *same* files (for example a bundled sample) gets the same ID.
- **The injection scanner is heuristic** (6/13 on novel payloads). The architecture contains the impact, but unflagged text can still reach the model as data.
- **Risk labels are a policy, not a sandbox.** Review every command before running it, including `low` ones.
- **Redaction is pattern-based**, so an unknown secret format can pass through.
- **LLM mode is untested against the real API in this project.** Its safety properties are tested only with an adversarial fake model.
