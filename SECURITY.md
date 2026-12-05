# Security

## Reporting a vulnerability
Please open a **private** GitHub security advisory (Security → Report a vulnerability) rather than a public issue.
Include steps to reproduce. We aim to acknowledge reports within 3 days.

## Threat model in one page
SENTINEL AI ingests **untrusted text** (logs, runbooks) and shows an LLM-assisted report to an operator.
The design rule is *the LLM selects, code verifies*: the model returns IDs only, and every command and citation is
copied verbatim from the parsed runbook/log, so injected text cannot become an instruction or a command.
Nothing the engine produces is ever executed.

## Layers
| Layer | Controls |
|---|---|
| Network | Docker: engine has no published port; UI bound to `127.0.0.1` unless `SENTINEL_BIND` is changed; containers run read-only, non-root, `cap_drop: ALL`, `no-new-privileges`, memory and pid limits |
| Authentication | `X-API-Key` on every data endpoint, constant-time comparison, fail-closed `SENTINEL_ENV=production`, minimum 24-char token, lockout after repeated failures (pre-auth) |
| Authorization | Per-session data scoping (reports list, uploaded runbooks), capability URLs for sharing a single report, bundled runbooks cannot be shadowed or deleted |
| Browser | Token stays server-side in the Next.js proxy; httpOnly + SameSite=Strict + Secure (over HTTPS) session cookie; Origin check on writes; route allowlist; enforced CSP, HSTS, `X-Frame-Options: DENY`, `nosniff` |
| Input | Body size caps before parsing, file-type/name allowlist, file-count and runbook quotas, strict ID patterns on every path parameter, bounded query ranges |
| Abuse / cost | Per-client read and write rate limits (bounded memory), daily LLM caps per instance and per session with automatic offline fallback, report retention and cap |
| Output | Secrets redacted before analysis and display, generic 500s with request id, `Cache-Control: no-store`, API CSP `default-src 'none'` |
| Supply chain | `pip-audit`, `npm audit`, Dependabot, CodeQL, least-privilege CI token, pinned lockfiles |

## Deploying beyond localhost
1. `SENTINEL_ENV=production` and a random `SENTINEL_API_TOKEN` (`./start.sh` generates one into `.env`).
2. Put TLS in front (Caddy, nginx, a cloud load balancer) and only then set `SENTINEL_BIND=0.0.0.0`.
3. Behind that proxy, which must overwrite `X-Forwarded-For`, set `SENTINEL_TRUST_PROXY=1` so rate limits are per real client.
4. Keep the engine private. Never publish port 8000.
5. Set `SENTINEL_LLM_DAILY_CAP` to a number you are happy to pay for. `0` disables the LLM.
6. Back up the `sentinel-data` volume if you need reports to survive.

## Known limits (honest list)
- There are no user accounts: a "session" is an anonymous cookie. Clearing cookies loses the list of your reports (the report links still work). Add real SSO before multi-tenant use.
- Rate limits and LLM caps are per process; run one engine replica, or move them to a shared store, before scaling out.
- A report link is a bearer secret: anyone holding the 128-bit id can read that report. The id is a hash of the
  inputs, so it is unguessable for private logs, but anyone who triages the *same* files (for example a bundled
  sample) gets the same id. Delete a report with `DELETE /api/v1/reports/{id}` from the session that created it.
- The prompt-injection scanner is heuristic and misses some phrasings (base64, homoglyphs, other languages).
  Safety does not rest on it: the model returns IDs only, never writes commands, citations or the incident summary,
  and cannot outrank a rule-confirmed root cause.
- Command risk labels are a policy, not a sandbox. `low` is granted only to allow-listed read-only commands;
  everything else needs approval. Review every command before running it.
