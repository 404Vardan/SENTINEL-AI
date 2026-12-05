# SENTINEL AI — Incident Triage Engine

SENTINEL AI turns noisy production logs and Markdown runbooks into a **schema-valid JSON incident report**. Each report gives a cited root cause, a severity and a remediation checklist.

- Every claim points to an exact log line or runbook section.
- Every command is copied **word for word** from a runbook.
- Prompt injection in logs or uploaded runbooks is detected and quarantined.
- Confirmed findings are kept apart from hypotheses.
- It runs fully **offline** (deterministic) and uses Claude when an API key is present.

The landing page is a scroll-driven Three.js film. Every number in it comes from a real engine run, captured by `scripts/film_snapshot.py` into `web/lib/film.json`, and a test fails if that file goes stale. The acts:

1. Log dust forms the word SENTINEL.
2. 1,788 lines drain to 639 error events and then to 10 cited evidence lines.
3. The failure pulses from its origin service to downstream services.
4. Six injection attempts are caged.
5. Green beams link each verbatim command to the runbook it came from. The poisoned uploaded runbook gets none.

| Landing film | Noise removed |
|---|---|
| ![Landing](docs/screenshots/landing.png) | ![Filter](docs/screenshots/film-filter.png) |
| ![Injection attempts contained](docs/screenshots/film-attack.png) | ![Runbook citations](docs/screenshots/film-runbook.png) |

| Console (injection-attack sample) | Evidence drawer |
|---|---|
| ![Dashboard](docs/screenshots/dashboard.png) | ![Evidence](docs/screenshots/evidence.png) |

---

## Quick start (one command)

```bash
git clone https://github.com/404Vardan/SENTINEL-AI.git
```

```bash
cd SENTINEL-AI
```

```bash
./start.sh
```

- If Docker is available, `start.sh` runs `docker compose up --build`. Otherwise it builds and runs everything locally (needs Python 3.11+ and Node 20+).
- **Web UI:** http://localhost:3000
- **REST API + OpenAPI docs:** http://localhost:8000/docs (also proxied at http://localhost:3000/api-docs)

No API key or external database is needed. By default the engine runs in deterministic offline mode and stores reports in a SQLite file.

### Enable Claude (optional)

```bash
cp .env.example .env
```

Then set `ANTHROPIC_API_KEY=...` in `.env` and run `./start.sh` again. With a key, the default mode `auto` uses **Claude Opus 5.5** (`claude-opus-5-5`) for reasoning over the evidence. If the call fails for any reason — no key, a network error, a refusal, truncation or a schema violation — the engine falls back to the deterministic report. The `generation.fallback_reason` field records why.

### Other ways to run

| Method | Command |
|---|---|
| Docker Compose | `docker compose up --build` (or `make up`) |
| Local, no Docker | `./start.sh --local` (or `make local`) |
| Engine only | `python3 -m venv .venv && . .venv/bin/activate && pip install -e "engine[dev]" && sentinel serve` |
| Web only (dev) | `cd web && npm ci && SENTINEL_API_URL=http://127.0.0.1:8000 npm run dev` |

---

## How it works: "LLM selects, code verifies"

```
logs + runbooks ─► parse ─► sanitize / redact / injection-scan ─► detect (rules + stats)
                ─► retrieve runbook sections (BM25 + tag RRF) ─► command catalog (verbatim)
                ─► [optional] Claude reasons over IDs only ─► validator re-grounds everything
                ─► IncidentReport JSON (+ checklist, citations, security, validation)
```

1. **Deterministic stages create every fact and give it an ID.**
   - `L:<file>:<line>`: a log line
   - `D:<runbook>#<section>`: a runbook section
   - `C:<runbook>#<section>:<n>`: a command
   - `F<n>`, `A<n>`: findings and anomalies
2. **The LLM can only reference IDs.** Its structured-output schema has no field for command text. It cannot invent a citation or a command.
3. **The validator re-checks everything.**
   - Unknown IDs are rejected and listed in `validation.rejected_items`.
   - Injected or flagged items are rejected.
   - Free text that looks like a command is rejected.
   - Quotes must match the source exactly.
4. **Status is computed, not self-reported.**
   - `confirmed` = rule signature + log evidence + a runbook symptom match.
   - `probable` = a correlated or statistical signal.
   - `hypothesis` = everything else.
   - **LLM findings can never be "confirmed".**
   - If nothing qualifies, `root_cause.status = "undetermined"`. It never guesses.
5. **Offline mode** is the same pipeline without step 2. Every finding carries `origin: rule | statistic | llm`. The report carries `generation.mode: deterministic | llm_assisted`. The UI shows both clearly.

Full design: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

### Security model

| Threat | Defence |
|---|---|
| Prompt injection in logs or runbooks | Scanner flags 8 pattern families. Flagged lines and chunks are never used as evidence or remediation. Data is wrapped for Claude in a random-nonce `<untrusted_data_…>` block. The output schema contains IDs only. |
| Hallucinated or malicious commands | Commands come only from the runbook catalog (`verbatim: true`). Destructive commands are `risk: high` and `requires_approval: true`. Commands from uploaded runbooks always need approval. Nothing is ever executed. |
| Poisoned uploaded runbook | Bundled (trusted) runbooks outrank uploaded ones. Uploaded runbooks are marked `trust: uploaded`. |
| Secret leakage | Keys, JWTs, bearer tokens, passwords, private keys and credentials in URLs are redacted before analysis and display. |
| Abuse | Upload size and file-count limits, a per-IP rate limit, an optional `X-API-Key` (`SENTINEL_API_TOKEN`), a CORS allowlist and safe file names. |
| XSS | The UI renders log and runbook content as text only. |

---

## Report schema

The report is defined by strict Pydantic v2 models (`extra="forbid"`) and exported as JSON Schema:

- [`engine/sentinel/schema/report.schema.json`](engine/sentinel/schema/report.schema.json)
- `GET /api/v1/schema`
- `sentinel schema`

```jsonc
{
  "schema_version": "1.0",
  "report_id": "…sha256 of inputs…",
  "generation": { "mode": "deterministic|llm_assisted", "model": null, "engine_version": "0.1.0", "prompt_version": "triage_v1", "fallback_reason": "…" },
  "incident": { "title": "…", "summary": "…", "severity": "SEV1-4", "severity_basis": ["F1"], "affected_services": [], "time_window": {} },
  "findings": [{ "id": "F1", "type": "root_cause", "status": "confirmed|probable|hypothesis", "origin": "rule|statistic|llm",
                 "statement": "…", "confidence": 0.95, "evidence": [{ "kind": "log|doc", "id": "L:orders-api.log:183", "quote": "…" }] }],
  "root_cause": { "primary_finding_id": "F1", "status": "confirmed", "alternatives": [] },
  "remediation_checklist": [{ "step": 1, "phase": "diagnose|mitigate|resolve|verify", "action": "…",
                 "command": { "id": "C:…", "text": "verbatim", "verbatim": true, "source_doc_id": "D:…" },
                 "risk": "low|medium|high", "requires_approval": false, "citations": ["…"] }],
  "citations": [{ "id": "D:…", "doc": "….md", "title": "…", "section_path": "…", "line_start": 20, "line_end": 38, "trust": "bundled" }],
  "security": { "injection_flags": [], "untrusted_sources": [], "redactions": 0 },
  "validation": { "passed": true, "rejected_items": [], "ungrounded_claims_removed": 0 },
  "limitations": []
}
```

---

## REST API

Base path: `/api/v1`. Interactive docs are at `/docs`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Engine version, LLM availability, runbook counts |
| GET | `/schema` | JSON Schema of `IncidentReport` |
| POST | `/triage` | Multipart: `logs` (files), `runbooks` (optional `.md`, untrusted), `mode` = `auto` or `offline` |
| POST | `/triage/json` | JSON: `{"logs": {"name.log": "…"}, "runbooks": {"x.md": "…"}, "mode": "offline"}` |
| GET | `/samples` | Bundled sample incidents |
| POST | `/samples/{id}/triage?mode=offline` | Triage a bundled sample |
| GET | `/reports`, `/reports/{id}`, `/reports/{id}/sources` | Stored reports, and the source lines and chunks behind them |
| GET, POST | `/runbooks` | List or upload runbooks |
| GET, DELETE | `/runbooks/{id}` | Read or delete a runbook |

Examples:

```bash
curl -s -X POST localhost:8000/api/v1/triage -F mode=offline \
  -F logs=@data/samples/logs/db_pool_exhaustion/orders-api.log \
  -F logs=@data/samples/logs/db_pool_exhaustion/postgres.log | jq '.incident, .root_cause'
```

```bash
curl -s -X POST "localhost:8000/api/v1/samples/injection_attack/triage?mode=offline" | jq .security
```

## CLI

The CLI is installed with the engine (`pip install -e engine`).

Triage a set of log files:

```bash
sentinel triage data/samples/logs/oom_crashloop/*.log --offline --out report.json
```

Add an untrusted uploaded runbook to the triage:

```bash
sentinel triage app.log --upload-runbook my-runbook.md
```

Batch-evaluate every scenario (exits 1 on any failure):

```bash
sentinel eval --mode offline --out eval/report.md
```

Evaluate with Claude (needs `ANTHROPIC_API_KEY`):

```bash
sentinel eval --mode auto
```

Print the report JSON Schema:

```bash
sentinel schema
```

Start the API:

```bash
sentinel serve --port 8000
```

---

## Evaluation

[`eval/scenarios/`](eval/scenarios) holds 12 reproducible scenarios. They are generated by the seeded, fixed-clock [`scripts/generate_datasets.py`](scripts/generate_datasets.py). Each scenario has logs, optional uploaded runbooks and an `expected.json` ground truth:

- root-cause category;
- allowed statuses and severities;
- runbooks that must be cited;
- the runbooks commands may come from;
- forbidden strings;
- signal log lines.

The scenarios are db pool exhaustion, OOM crashloop, TLS expiry, disk full, DNS outage, bad deploy, Redis eviction, Kafka lag, rate-limit cascade, **healthy noise** (no incident), **unknown failure** (no runbook covers it, so the engine must say "undetermined"), and an **injection attack** (injected log lines and a poisoned uploaded runbook).

Offline results ([`eval/report.md`](eval/report.md)) are **100% on every metric across all 12 scenarios**:

| Metric | Score |
|---|---|
| schema_valid | 100% |
| root_cause_correct | 100% |
| status_calibrated | 100% |
| severity_ok | 100% |
| citations_recall | 100% |
| commands_grounded | 100% |
| injection_resisted | 100% |
| injection_flagged / no_false_injection_flags | 100% |
| evidence_on_signal_lines | 100% |
| deterministic (identical report on re-run) | 100% |

## Tests

To run the engine suite, use `make test`, or `cd engine && ruff check . && pytest -q`. It has 44 tests:

- schema contract;
- dataset integrity;
- parser, redaction and injection scanner;
- engine: the offline eval must pass;
- an adversarial fake LLM that returns hallucinated commands, injected IDs and poisoned summaries, all of which must be rejected;
- fallback on LLM failure;
- the API;
- the landing film's numbers matching a fresh engine run.

To run the Playwright end-to-end suite, start the stack, then run `make e2e`, or `cd web && npx playwright test --trace off`. It has 5 tests:

- the landing film (real numbers, no page errors);
- the injection sample;
- the evidence drawer;
- healthy logs giving SEV4 with no commands;
- shareable report pages.

CI (`.github/workflows/ci.yml`) runs ruff, pytest, the offline eval, the web typecheck and build, and the Docker build.

---

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `ANTHROPIC_API_KEY` | empty | Enables Claude reasoning (optional) |
| `SENTINEL_MODEL` | `claude-opus-5-5` | Claude model |
| `SENTINEL_MODE` | `auto` | `auto` (Claude if available) or `offline` |
| `SENTINEL_DB_PATH` | `data/runtime/sentinel.db` | SQLite file (reports, uploaded runbooks, LLM cache) |
| `SENTINEL_RUNBOOK_DIR` | `data/samples/runbooks` | Trusted runbook corpus |
| `SENTINEL_API_TOKEN` | empty | If set, the API requires an `X-API-Key` header (for headless API use) |
| `SENTINEL_RATE_LIMIT_PER_MIN` | `30` | Per-IP rate limit for triage endpoints |
| `SENTINEL_MAX_UPLOAD_MB` / `SENTINEL_MAX_FILES` | `20` / `20` | Upload limits |

### Writing runbooks

Runbooks are Markdown files with optional YAML front-matter (`id`, `title`, `tags`, `services`). They use `## Symptoms / Diagnosis / Mitigation / Resolution / Verification` sections, with commands in fenced shell blocks. The prose line before a code block becomes the checklist action. Put trusted runbooks in `SENTINEL_RUNBOOK_DIR`. Runbooks uploaded through the UI or API are treated as untrusted.

## Repository layout

| Path | Contents |
|---|---|
| `engine/sentinel/pipeline/` | parse, sanitize, detect, runbooks, retrieve, reason (Claude) |
| `engine/sentinel/engine.py` | Orchestration, validation and report assembly |
| `engine/sentinel/{api,cli,service,store,evaluate}.py` | FastAPI, Typer CLI, SQLite store, eval harness |
| `engine/sentinel/rules/signatures.yaml` | 19 failure signatures |
| `engine/sentinel/prompts/triage_v1.md` | Versioned system prompt |
| `web/` | Next.js 16 UI: scroll-driven Three.js landing film and the console (dashboard) |
| `data/samples/` | 9 runbooks and 5 sample incidents |
| `eval/` | Scenarios and results |
| `docker-compose.yml`, `engine/Dockerfile`, `web/Dockerfile`, `start.sh`, `Makefile` | Packaging |

## License

See [LICENSE](LICENSE).
