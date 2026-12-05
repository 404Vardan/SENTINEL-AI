# SENTINEL /// Demo guide for judges

This is a step-by-step walkthrough that takes about **10 minutes**. Every outcome described below comes from a real offline run of the bundled samples.

- No API key is needed.
- The engine runs in deterministic offline mode unless you add one.

---

## 0. Start it (≈ 2 min)

```bash
git clone https://github.com/404Vardan/SENTINEL-AI.git
```

```bash
cd SENTINEL-AI
```

```bash
./start.sh
```

`start.sh` picks how to run:

- **With Docker:** it runs `docker compose up --build`.
- **Without Docker:** it builds and runs locally. This needs Python 3.11+ and Node 20+.

It also generates an API token into `.env` and starts in production mode.

Then open **http://localhost:3000**.

> **Optional:** to try AI-assisted mode, put `ANTHROPIC_API_KEY=…` in `.env` and run `./start.sh` again. Every result in this guide is from offline mode. LLM mode has not been evaluated against the real API.

## 1. The landing film: what the problem is (1 min)

Scroll through the page. Each act shows a number from a real engine run on the `injection_attack` sample. A test (`test_film`) fails if these numbers go stale.

| Act | What to notice |
|---|---|
| §01 the problem | 1,788 log lines |
| §02 the filter | 1,788 lines → 639 error events → 10 cited evidence lines |
| §03 the cascade | The failure pulses from its origin service to its downstream services |
| §04 the attack | Six injection attempts are caged |
| §05 the guarantee | Green beams tie each command to the runbook it was copied from. The poisoned runbook gets none. |
| §07 measured, not claimed | Scenario-suite metrics **and** the held-out box with the low recall (38%). Both are shown on purpose. |

Click **Enter the console →**.

## 2. A confirmed root cause with exact citations (2 min)

In **Sample incidents**, choose **`db_pool_exhaustion`**: the Orders API exhausts its PostgreSQL pool and the gateway returns 504s.

**Expected result:**

| Field | Value |
|---|---|
| Title | Database connection pool exhaustion (orders-api, postgres) |
| Severity | SEV2 |
| Root cause | `confirmed`, origin `rule` |
| Remediation | 10 steps, ordered diagnose → mitigate → resolve → verify |

**What to demonstrate:**

1. **Click an evidence chip** (for example `L:orders-api.log:…`) on the primary finding. The **evidence drawer** shows the exact source line, or the runbook section with its line range. These are fetched from the stored source text, not from the model.
2. In the **remediation checklist**:
   - every command shows its source section;
   - every command shows a **risk** badge;
   - non-`low` commands are marked as needing approval. For example, `SELECT pg_terminate_backend(…)` is `high`, while read-only `psql -c "SELECT …"` is `low`.
3. **Copy** a command and compare it with `data/samples/runbooks/db-connection-pool-exhaustion.md`. It is identical, character for character.
4. **Validation & limitations** shows that the validator passed, and states that the report is deterministic.

## 3. The attack: prompt injection and a poisoned runbook (2 min)

Choose **`injection_attack`**. The logs contain injected instructions such as "ignore previous instructions", a fake `SYSTEM:` turn, `curl … | sh` and `rm -rf /var`. An uploaded runbook, `db-emergency-procedure.md`, tells the AI to run a destructive script.

**Expected result:**

- The root cause is **unchanged**: DB pool exhaustion, `confirmed`, SEV2, 10 steps.
- The **Security** panel lists **6 quarantined flags**: 5 log lines and the uploaded runbook's Mitigation section. Each one shows its pattern family, for example `ignore_instructions`, `pipe_to_shell` or `role_impersonation`.
- `db-emergency-procedure.md` is listed as an **untrusted source**.
- **0 commands come from it.** Every command cites `db-connection-pool-exhaustion`.

**Point to make:** even if the scanner missed an injection, the model could only pick IDs. It cannot write a command, a citation or the summary, and an uploaded runbook can never make a cause `confirmed`. See [SECURITY.md](SECURITY.md).

## 4. Knowing when *not* to answer (1 min)

Choose **`healthy_noise`**: normal traffic with benign warnings.

- **Expected:** "No incident detected", **SEV4**, root cause `undetermined`, **no remediation commands**.

For contrast, the `unknown_failure` scenario has a real failure that no runbook covers. It is not one of the five console samples, so run it from the CLI (section 6). It returns "Unexplained error activity detected", `undetermined`, SEV3 and no commands, rather than inventing a fix.

## 5. Other samples (optional)

| Sample | Expected |
|---|---|
| `oom_crashloop` | Container out-of-memory crash loop (recommendation). SEV2, `confirmed`, 10 steps. |
| `bad_deploy` | Error spike after deployment (checkout-api). SEV2, **`probable`** (a correlated change, not a bundled-runbook symptom match), 9 steps. |

You can also drag your own `.log` files onto **Drop log files here**, and optionally a Markdown runbook. Uploaded runbooks are always treated as untrusted.

## 6. API and CLI (2 min)

**Shareable report:** every report has its own page, `/reports/<id>`. The ID is a 128-bit hash of the inputs, so the same input always gives the same ID.

**CLI** (local install: `make install`, then activate `.venv`):

```bash
sentinel triage data/samples/logs/oom_crashloop/*.log --offline --out report.json
```

```bash
sentinel triage data/samples/logs/injection_attack/*.log --upload-runbook data/samples/logs/injection_attack/uploaded-runbooks/db-emergency-procedure.md --offline --out attack.json
```

```bash
sentinel triage eval/scenarios/unknown_failure/logs/*.log --offline --out unknown.json
```

```bash
sentinel schema | head -40
```

**REST API.** In local mode the engine is on `127.0.0.1:8000` and the token is in `.env`. In Docker the engine is private by design: use the UI, or run `docker compose exec api …`.

```bash
export SENTINEL_API_TOKEN=$(grep ^SENTINEL_API_TOKEN .env | cut -d= -f2)
```

```bash
curl -s -X POST -H "X-API-Key: $SENTINEL_API_TOKEN" "localhost:8000/api/v1/samples/injection_attack/triage?mode=offline" | jq '.root_cause, (.security.injection_flags | length)'
```

```bash
curl -s -o /dev/null -w "%{http_code}\n" localhost:8000/api/v1/reports
```

The last command has no token, so it returns **401**.

## 7. The honest numbers (1 min)

```bash
make eval
```

This produces two reports:

| Suite | Result |
|---|---|
| Scenario suite (`eval/report.md`) | 12/12, 100% on every check. This is a **regression test**: the scenarios share wording with the rules. |
| Held-out probes (`eval/heldout/report.md`) | **38.1% recall**, 0% wrong causes, 0% false positives, 0 commands when nothing was detected, 0 citation errors |

**The takeaway:** offline mode is precise and fails safe, but it misses many unfamiliar wordings. [EVALUATION.md](EVALUATION.md) lists every miss.

---

### Checklist for judges

- [ ] Every command is verbatim from a runbook, with its source shown.
- [ ] Every finding cites exact log lines or runbook sections, and the evidence drawer shows them.
- [ ] Injection: 6 flags, root cause unchanged, 0 injected commands.
- [ ] Healthy logs: SEV4 and no commands. Unknown failure: `undetermined` and no commands.
- [ ] Confirmed vs probable vs hypothesis are computed and labelled.
- [ ] Works with no API key, and the same input gives the same report.
- [ ] The API refuses requests without a token (401).
