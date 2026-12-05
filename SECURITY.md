# Security policy

## Reporting a vulnerability

Please **do not open a public issue.** Report vulnerabilities privately through [GitHub Security Advisories](https://github.com/404Vardan/SENTINEL-AI/security/advisories/new) (Security → Report a vulnerability).

Please include:

- the affected component (engine, API, web proxy, CLI or Docker setup) and the commit;
- steps to reproduce, or a proof of concept, using synthetic data only;
- the impact as you understand it.

We aim to acknowledge reports within **3 days** and to agree on a disclosure timeline with you.

## Supported versions

| Version | Supported |
|---|---|
| `main` (latest commit) | ✅ |
| Anything older | ❌ Update to `main` |

## Scope

**In scope:**

- getting a command, citation or summary text into a report that did not come from verified sources;
- making an uploaded runbook or a log line change a `confirmed` root cause;
- bypassing authentication or session scoping;
- leaking the engine token or secrets the redactor should remove;
- XSS or CSRF in the UI;
- resource exhaustion that bypasses the documented limits.

**Known and documented** (reports that improve them are welcome, but they are not new vulnerabilities):

- the heuristic injection scanner misses some phrasings;
- report links are bearer capability URLs;
- rate limits are per process.

See [docs/SECURITY.md §7](docs/SECURITY.md#7-known-limitations).

## Design and deployment

The full security design is in **[docs/SECURITY.md](docs/SECURITY.md)**: trust boundaries, prompt-injection handling, authentication, secret redaction, the command-risk model and known limits.

### Deploying beyond localhost

1. Set `SENTINEL_ENV=production` and a random `SENTINEL_API_TOKEN` of at least 24 characters. `./start.sh` generates one into `.env`.
2. Put TLS in front (Caddy, nginx or a cloud load balancer). Only then set `SENTINEL_BIND=0.0.0.0`.
3. Behind that proxy, which must overwrite `X-Forwarded-For`, set `SENTINEL_TRUST_PROXY=1`.
4. Keep the engine private. Never publish port 8000.
5. Set `SENTINEL_LLM_DAILY_CAP` to an amount you are willing to pay for. `0` disables the LLM.
6. Back up the `sentinel-data` volume if reports must survive.

SENTINEL never executes commands. **Review every suggested command before running it**, including commands labelled `low` risk.
