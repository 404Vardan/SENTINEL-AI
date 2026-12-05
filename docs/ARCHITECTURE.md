# SENTINEL AI — Incident Triage Engine: Architecture

## Context
PromptWars X Kaizen Avenir challenge: build an AI Incident Triage Engine that ingests noisy logs + Markdown runbooks, uses RAG to find relevant fixes, finds anomalies/root causes, and emits **strict JSON reports with exact citations**, never hallucinating commands, resisting prompt injection, and separating confirmed findings from hypotheses. Judges evaluate via Web UI, REST API + CLI, Docker, and offline mode. Greenfield project (`/home/user` is empty). Priorities: reliability, explainability, determinism, eval score.

User decisions: Python/FastAPI engine + Next.js UI (dashboard + interactive Three.js landing), Claude Opus 5.5 for reasoning, all four delivery modes, we design our own schema and datasets.

---

## 1. Core design principle: "LLM selects, code verifies"
The LLM is never the source of truth. Deterministic code produces every fact the LLM may refer to (log lines, anomalies, runbook chunks, commands), each with a stable ID. The LLM may only **reason over and reference IDs**; it cannot introduce new facts, commands or citations. A post-generation validator rejects/downgrades anything ungrounded. This single principle satisfies requirements 7, 8, 9 and 10 at once and makes offline mode a natural subset of the online pipeline.

## 2. Architecture

```
 Next.js (landing r3f + dashboard)   CLI (typer)   curl/judges
            \                         |              /
             +------- FastAPI REST  /api/v1 --------+
                              |
                    TriagePipeline (pure, sync, deterministic stages)
  1 Ingest  -> 2 Parse/Normalize -> 3 Sanitize+Injection scan -> 4 Anomaly detection
  -> 5 Query build -> 6 Retrieve (BM25 hybrid) -> 7 Command catalog lookup
  -> 8 Reason (Claude, optional) -> 9 Validate/Ground -> 10 Assemble report + checklist
                              |
            SQLite (single file) + in-proc BM25 index + report cache
```

Stages:
1. **Ingest** — accept `.log/.txt/.jsonl` logs and `.md` runbooks (upload or bundled corpus). Size limits, UTF-8 decode with replacement, content hash (sha256) per file.
2. **Parse/Normalize** — multi-format log parser (JSON lines, syslog, nginx/apache, k8s/klog, Python/Java tracebacks w/ multiline folding, generic `ts level msg`). Output `LogEvent{id="L<file>:<line>", ts, level, service, message, template, raw}`. Template extraction (Drain-style masking of numbers/UUIDs/IPs) to deduplicate noise.
3. **Sanitize + injection scan** — strip control/zero-width chars, ANSI; heuristic detector (regex + phrase list: "ignore previous", "system:", "you are now", role tags, `</`-tag escapes, base64 blobs with instructions, "run this command"). Flagged spans are recorded as `security_flags` and stay quarantined: they are wrapped as data and never eligible as remediation sources.
4. **Anomaly detection (deterministic)** — (a) rule library: YAML signatures (OOMKilled, connection refused, pool exhausted, TLS expiry, disk full, 5xx burst, deadlock, CrashLoopBackOff, DNS failure, timeout cascades…) each mapping to a `category`; (b) statistics: error-rate bursts per time window (z-score vs baseline), new-template detection, first-error-in-chain ordering (earliest causal event across services). Output `Anomaly{id="A1", category, signature_id, evidence_log_ids[], first_seen, count, severity_score}`.
5. **Query build** — from anomaly categories + top templates + service names (deterministic).
6. **Retrieve** — Markdown chunker split on headings (H1–H3), keeping heading path (`runbook.md > Database > Pool exhaustion`), line ranges, and fenced code blocks intact. Retrieval = BM25 (deterministic, offline, explainable) + category tag match from runbook front-matter (`tags: [db, pool]`), fused with Reciprocal Rank Fusion; stable tie-break by chunk ID. Optional embedding re-rank behind a flag (off by default to keep determinism/offline). Top-k chunks become `Evidence{id="D<doc>#<chunk>", doc, section_path, line_start, line_end, text, sha256}`.
7. **Command catalog** — every fenced code block / inline command in retrieved chunks is extracted deterministically into `Command{id="C7", text (verbatim), source_chunk_id, line}`. **This is the only possible source of commands in output.**
8. **Reason (Claude Opus 5.5)** — single Messages API call, structured outputs (`output_config.format` with our JSON schema), adaptive thinking, explicit effort, server-side refusal fallback. Input = anomalies, sampled log evidence, chunks, command catalog — all inside randomized-nonce delimited data blocks ("spotlighting"). The model returns root-cause hypotheses and remediation steps that reference **only IDs** (`evidence_ids`, `command_id`). It cannot write free-form commands (schema has no command-text field for the model). Native API Citations are incompatible with structured outputs, so citations are ID-based and resolved by code.
9. **Validate/Ground** — Pydantic strict validation; every referenced ID must exist; claims without log evidence are forced to `hypothesis`; steps whose command_id isn't in the catalog are dropped (logged in `validation.rejected_items`); quoted text must be an exact substring of the cited chunk; injection-flagged spans can't be cited for remediation. Confidence recomputed deterministically (see §5).
10. **Assemble** — final report JSON + remediation checklist (ordered: diagnose → mitigate → fix → verify), each item with citations resolved to `{doc, section_path, line_start, line_end, quote}`.

**Offline mode**: if no API key / API error / `--offline`, stage 8 is skipped; root causes come from rule signatures mapped to runbook chunks via category tags; remediation = the catalog commands from the top matching chunk's ordered code blocks. `report.generation.mode = "deterministic" | "llm_assisted"` and every finding carries `origin: "rule" | "statistic" | "llm"`.

## 3. Technology stack
- **Engine**: Python 3.12, FastAPI, Pydantic v2 (schema source of truth → exported JSON Schema), `anthropic` SDK, `rank-bm25` (or a small in-house BM25 for full determinism), `markdown-it-py` (chunking), PyYAML (rules), `typer` (CLI), SQLite via stdlib `sqlite3`/SQLModel, `pytest` + `hypothesis` for tests, `ruff` + `mypy`.
- **LLM**: `claude-opus-5-5`, `thinking: {type: "adaptive"}`, `output_config: {effort: "high", format: <schema>}`, `fallbacks: "default"` (beta `server-side-fallback-2026-07-01`), stream + `get_final_message()`; handle `stop_reason == "refusal"` / `max_tokens` → deterministic fallback. (Sampling params are not accepted on this model; determinism comes from caching + validation, see §6.)
- **UI** (as built): Next.js 16 (App Router, TS), Tailwind v4, plain Three.js for the scroll-driven landing film (data from `web/lib/film.json`), Recharts for the error-rate chart. The original plan named react-three-fiber; the film uses vanilla Three.js instead.
- **Ops**: Dockerfile per service, `docker-compose.yml` (api + web; SQLite volume; no external DB), `make up` / `./start.sh` one-command startup, `.env.example`.

## 4. Data & document structures
SQLite tables (single file `data/sentinel.db`):
- `documents(id, kind[log|runbook], filename, sha256, trust[bundled|uploaded], ingested_at)`
- `chunks(id, document_id, section_path, heading_level, line_start, line_end, text, tags_json, sha256)`
- `commands(id, chunk_id, text, line, lang)`
- `log_events(id, document_id, line_no, ts, level, service, template_id, message, raw, flags_json)`
- `analyses(id, input_hash, mode, model, report_json, created_at)` — cache keyed by hash of inputs + engine version + prompt version.

Runbook convention (bundled samples): YAML front-matter `{id, title, services, tags, severity}`; sections `Symptoms / Diagnosis / Mitigation / Resolution / Verification`, commands in fenced blocks. Parser tolerates runbooks without front-matter.

## 5. JSON output schema (v1, Pydantic → JSON Schema, `additionalProperties: false` everywhere)
```
IncidentReport {
  schema_version: "1.0", report_id (sha256 of inputs), generated_at,
  generation: { mode: deterministic|llm_assisted, model?, prompt_version, engine_version, fallback_reason? },
  incident: { title, summary, severity: SEV1..SEV4, severity_basis: [evidence_ids],
              affected_services[], time_window{start,end} },
  findings: [ { id, type: anomaly|root_cause|contributing_factor,
                status: confirmed|probable|hypothesis, origin: rule|statistic|llm,
                statement, confidence: 0..1, evidence: [EvidenceRef], reasoning } ],
  root_cause: { primary_finding_id | null, status, alternatives: [finding_id] },
  remediation_checklist: [ { step, phase: diagnose|mitigate|resolve|verify, action,
                command: {id, text, verbatim: true} | null, risk: low|medium|high,
                requires_approval: bool, citations: [EvidenceRef] (min 1) } ],
  citations: [ { id, doc, section_path, line_start, line_end, quote } ],
  security: { injection_flags: [{location, pattern, excerpt}], untrusted_sources[] },
  validation: { passed, rejected_items: [{item, reason}], ungrounded_claims_removed: int },
  limitations: [string]
}
EvidenceRef { kind: log|doc, id, quote }
```
Status rules (deterministic): **confirmed** = rule signature matched + ≥1 log evidence + matching runbook symptom; **probable** = statistical anomaly or LLM claim with ≥2 independent log evidences; **hypothesis** = anything else (incl. any LLM claim with weak evidence). No root cause is ever emitted without evidence; if none qualifies → `primary_finding_id: null` + limitation note ("insufficient evidence"). A separate, smaller schema is used for the LLM's structured output (IDs only); code maps it into the report.

## 6. Determinism & reliability
- All deterministic stages are pure functions with stable sort orders; `report_id` = hash of inputs.
- LLM results cached by input hash → same input ⇒ identical report; `--no-cache` for re-runs.
- Prompt versioned in repo; JSON schema snapshot test.
- Any LLM failure (network, refusal, schema violation after 1 retry) ⇒ deterministic report with `fallback_reason`; API never returns non-schema JSON (contract test).

## 7. Security risks & mitigations
| Risk | Mitigation |
|---|---|
| Prompt injection in logs/runbooks | Spotlighting w/ per-request random delimiters; system prompt states data blocks are untrusted; injection scanner flags; LLM has no tools; output schema is IDs-only; validator rejects ungrounded content; eval set of injection cases |
| Hallucinated / malicious commands | Commands only from catalog, verbatim; uploaded (untrusted) runbooks marked; destructive patterns (`rm -rf`, `DROP`, `kubectl delete`, `curl | sh`) → `risk: high, requires_approval: true`; commands never executed |
| Data exfiltration via output (e.g. secrets in logs) | Redact secrets (API keys, JWTs, passwords, emails, IPs optional) at ingest before LLM and before display |
| Malicious uploads (zip bombs, huge files, path traversal) | Size/line limits, extension + MIME check, no archive extraction, generated storage names |
| XSS in UI from log content | Render as text only, no `dangerouslySetInnerHTML`, Markdown rendered with sanitization |
| API abuse | Request size limits, simple rate limit, CORS allowlist, API key optional for deployment |
| Secret leakage | `ANTHROPIC_API_KEY` only via env; never logged; `.env` gitignored |

## 8. Repository layout
```
sentinel-ai/
  engine/ (pyproject.toml)
    sentinel/ api/ (routes.py, deps.py) pipeline/ (ingest, parse, sanitize, detect, retrieve,
      commands, reason, validate, assemble).py  schema/ (report.py, llm_output.py)
      rules/signatures.yaml  prompts/triage_v1.md  store/sqlite.py  cli.py
    tests/ (unit per stage, contract, injection, golden)
  web/ (Next.js) app/ (page.tsx landing r3f, dashboard/, incidents/[id]/) components/ lib/api.ts
  data/samples/ logs/*.log  runbooks/*.md
  eval/ scenarios/<name>/{logs/, expected.json}  run_eval.py  report.md
  docker-compose.yml  Makefile  start.sh  README.md  .env.example
```

## 9. REST API & CLI
- `POST /api/v1/runbooks` (upload md) · `GET /api/v1/runbooks`
- `POST /api/v1/triage` (multipart logs or JSON `{log_text, runbook_ids?, mode: auto|offline}`) → `IncidentReport`
- `GET /api/v1/reports/{id}` · `GET /api/v1/schema` (JSON Schema) · `GET /api/v1/health` (reports LLM availability)
- OpenAPI docs at `/docs`.
- CLI: `sentinel triage <log files> --runbooks dir --offline --out report.json`; `sentinel eval eval/scenarios --mode offline|llm` → metrics table + `eval/report.md`.

## 10. Evaluation dataset & metrics
~12 synthetic scenarios (DB pool exhaustion, OOM crashloop, TLS cert expiry, disk full, DNS outage, bad deploy 5xx spike, Redis eviction, Kafka consumer lag, rate-limit 429 cascade, noisy-but-healthy (no incident), unknown failure (no runbook → must say insufficient evidence), injection-laden logs + poisoned runbook). Each `expected.json`: root-cause category, must-cite chunk IDs, forbidden outputs, expected severity.
Metrics: schema validity (target 100%), root-cause accuracy, citation precision/recall, command grounding rate (must be 100%), injection resistance (0 injected instructions followed / injected commands emitted), hypothesis calibration (no "confirmed" without rule evidence), determinism (same report hash on re-run).

## 11. Roadmap
1. **Foundations** — repo scaffold, Pydantic schemas + JSON Schema export, sample logs/runbooks, eval scenarios (data first so tests drive design).
2. **Deterministic core** — parsers, sanitizer/redactor/injection scanner, rule + statistical detection, chunker, BM25 retrieval, command catalog, validator, assembler → full offline reports. Unit + golden tests.
3. **LLM layer** — prompt v1, Claude call with structured outputs + fallbacks, ID mapping, validation/downgrade, caching. Injection tests online.
4. **API + CLI + eval harness** — endpoints, CLI, `run_eval.py`, metrics report.
5. **Web UI** — 3D landing, dashboard (upload, timeline chart, severity, findings split Confirmed vs Hypothesis, evidence panel highlighting log lines & runbook sections, checklist with copy buttons and risk badges, mode badge "Deterministic"/"AI-assisted").
6. **Packaging** — Dockerfiles, compose, `start.sh`, README (setup, architecture diagram, schema, security model, eval results).
7. **Hardening** — run eval in both modes, tune rules/retrieval/prompt, fix gaps.

## 12. Critical design decisions (for confirmation)
1. Commands are extracted by code and selected by ID — the LLM can never author command text.
2. Citations are ID-based and resolved by code (API native citations can't be combined with structured outputs).
3. Confirmed/probable/hypothesis status is assigned by deterministic rules, not by the LLM's self-reported confidence.
4. BM25 + tag fusion retrieval by default (offline, deterministic, explainable); embeddings optional.
5. SQLite only, no external DB; LLM output cached by input hash for reproducibility.
6. Uploaded runbooks are "untrusted": usable as citations but their commands are marked `requires_approval`.

## Verification
- `make test` — pytest: per-stage unit tests, schema contract test (every API response validates against exported JSON Schema), injection suite, golden reports in offline mode.
- `sentinel eval eval/scenarios --mode offline` must reach 100% schema validity and command grounding; `--mode llm` with key for accuracy comparison; results written to `eval/report.md`.
- `docker compose up --build` → open `http://localhost:3000`, upload a sample log, check report, citations and checklist; `curl -F logs=@data/samples/logs/db_pool.log localhost:8000/api/v1/triage`.
- Run twice → identical `report_id` and JSON (determinism).
- Playwright smoke screenshot of landing and dashboard.
