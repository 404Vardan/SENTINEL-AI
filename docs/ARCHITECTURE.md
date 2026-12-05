# SENTINEL /// Architecture

> **The LLM selects. Code verifies.**
> Deterministic code turns logs and runbooks into facts, and gives each fact an ID. The model may only reason over those IDs.
> Code re-checks every ID, quote and command against the source files. Then code writes the report.

This document covers:

- the pipeline;
- component responsibilities;
- data flow through the services;
- the split between deterministic code and the LLM.

The report contract lives in [`engine/sentinel/schema/report.schema.json`](../engine/sentinel/schema/report.schema.json). Security is covered in [SECURITY.md](SECURITY.md) and evaluation in [EVALUATION.md](EVALUATION.md).

---

## 1. System context

```mermaid
flowchart LR
  user([Operator / judge]) -->|browser| web["Web UI<br/>Next.js 16"]
  cli([CLI user]) -->|sentinel triage| engine
  web -->|"/api/v1/* via server-side proxy<br/>(adds X-API-Key + session id)"| engine["Engine<br/>FastAPI · Python 3.11+"]
  engine --> db[("SQLite<br/>reports · uploaded runbooks · LLM cache")]
  engine --> rb[/"Bundled runbooks<br/>(trusted, read-only)"/]
  engine -. "optional, only with ANTHROPIC_API_KEY" .-> claude["Claude API<br/>claude-opus-5-5"]
```

| Deployment | What is reachable |
|---|---|
| Docker Compose | Only the UI is published, on `${SENTINEL_BIND:-127.0.0.1}:3000`. The engine is reachable only inside the compose network, and only with the token. |
| Local (`./start.sh --local`) | The UI is on `localhost:3000` and the engine on `127.0.0.1:8000`. `start.sh` generates the token. |
| CLI | No server is involved. The CLI calls the same `TriageEngine` in-process. |

## 2. The triage pipeline

```mermaid
flowchart TD
  A["Inputs<br/>log files · bundled runbooks · uploaded runbooks (untrusted)"] --> P
  subgraph DET["Deterministic: always runs, same input gives the same output"]
    P["1 · Parse<br/>multi-format log parser → LogEvent L:file:line"] --> S
    S["2 · Sanitize<br/>strip ANSI / zero-width · redact secrets · injection scan"] --> D
    D["3 · Detect<br/>19 YAML signatures + unexplained error bursts → Anomaly A&lt;n&gt;"] --> R
    R["4 · Retrieve<br/>runbook chunks: BM25 + category-tag RRF → D:runbook#section"] --> C
    C["5 · Command catalog<br/>fenced code blocks, verbatim → C:runbook#section:n"] --> K
    K["6 · Candidates + status<br/>confirmed / probable / hypothesis"]
  end
  K --> Q{"LLM available<br/>and mode = auto?"}
  Q -- no --> V
  Q -- yes --> L["7 · Reason (optional)<br/>Claude sees an ID-labelled context and returns IDs only"]
  L --> V["8 · Validate and merge<br/>unknown / flagged IDs rejected · rules outrank the model"]
  V --> O["9 · Assemble<br/>IncidentReport JSON · checklist · citations · security · validation"]
```

| # | Stage | Module | Output |
|---|---|---|---|
| 1 | Parse | `pipeline/parse.py` | `LogEvent` with ID `L:<file>:<line>`, timestamp, level, service and a masked template |
| 2 | Sanitize | `pipeline/sanitize.py` | Cleaned text, secret redactions (8 kinds) and injection flags (8 pattern families) |
| 3 | Detect | `pipeline/detect.py`, `rules/signatures.yaml` | `Anomaly` list: rule matches by role (cause, symptom, change) plus statistical bursts |
| 4 | Retrieve | `pipeline/runbooks.py`, `pipeline/retrieve.py` | Ranked runbook chunks (`D:<runbook>#<slug>`) with line ranges and a `trust` level |
| 5 | Command catalog | `pipeline/runbooks.py` | `C:<runbook>#<slug>:<n>`: every command, copied verbatim. **The only place a command can come from.** |
| 6 | Candidates | `engine.py` (`_candidates`, `_match_runbook`) | Root-cause candidates, each with a computed status |
| 7 | Reason | `pipeline/reason.py`, `prompts/triage_v1.md` | `LLMTriage`: finding and command **IDs**, plus commentary |
| 8 | Validate / merge | `engine.py` (`_merge_llm`, `finalize_validation`) | Accepted items. Rejected ones go to `validation.rejected_items`. |
| 9 | Assemble | `engine.py`, `schema/` | Strict Pydantic `IncidentReport` (`extra="forbid"` everywhere) |

### 2.1 Stable IDs: the vocabulary the model is limited to

| ID | Meaning | Created by |
|---|---|---|
| `L:orders-api.log:183` | One log line | parser |
| `A3` | A detected anomaly | detector |
| `D:db-connection-pool-exhaustion#mitigation` | One runbook section, with its line range | runbook chunker |
| `C:db-connection-pool-exhaustion#mitigation:2` | The 2nd command in that section, verbatim | command catalog |
| `F1` | A finding in the report | report assembler |

The model's structured-output schema has **no field for command text, citation text or quotes**. It can only name IDs that already exist.

### 2.2 Status is computed, never self-reported

```mermaid
flowchart LR
  c[Candidate] --> r{Rule signature matched<br/>with log evidence?}
  r -- no --> st{Statistical burst?}
  st -- yes --> prob1[probable]
  st -- no --> hyp[hypothesis]
  r -- yes --> b{"Runbook is bundled (trusted)<br/>and ≥ 2 symptom terms match?"}
  b -- yes --> conf[confirmed]
  b -- no --> prob2["probable<br/>(an uploaded runbook can never confirm)"]
  llm[Finding proposed only by the LLM] --> hyp2["probable if ≥ 2 error-level log lines,<br/>else hypothesis · never confirmed"]
```

- If no candidate qualifies, `root_cause.status = "undetermined"` and no remediation commands are emitted.
- Severity (SEV1–SEV4) is also computed: it comes from the signature, a gateway-5xx symptom raises it, and a cause that is only a hypothesis lowers it one level.

### 2.3 Retrieval

- Runbooks are split on H1–H3 headings. Each chunk keeps its section path, line range and fenced code blocks.
- Ranking is **BM25** (k1 = 1.4, b = 0.75) fused by **Reciprocal Rank Fusion** (k = 60) with a bonus when the front-matter `tags` contain the anomaly's category.
- Ties are broken by chunk ID, so ranking is deterministic.
- Bundled runbooks outrank uploaded ones.
- No embeddings are used, so retrieval works offline and every ranking can be explained.

### 2.4 Command risk

`pipeline/risk.py` labels every command; it never runs anything.

| Risk | Rule |
|---|---|
| `high` | Matches the destructive pattern list: `rm`, `drop`, `delete`, `prune`, `kill`, `--force`, `kubectl drain`, `terraform apply`, recursive `chmod`/`chown`, download-and-execute, writes to `/etc`, and similar. |
| `low` | Every pipeline stage is on the read-only allowlist (`kubectl get/describe/logs`, `SELECT`/`SHOW` via `psql -c`, `redis-cli INFO`, `df`, `grep`…), with no redirection to files and no command substitution. |
| `medium` | Everything else. A command the policy does not recognise is never `low`. |

`requires_approval = risk != "low" or the runbook is not bundled`.

## 3. Deterministic core and LLM assistance

| Concern | Deterministic code | LLM (optional) |
|---|---|---|
| Parsing, redaction, injection scan | ✅ always | — |
| Anomaly detection | ✅ 19 signatures + bursts | — |
| Runbook retrieval and command extraction | ✅ BM25 + RRF, verbatim catalog | — |
| Root-cause choice | ✅ a `confirmed` or `probable` rule cause always wins | May **propose** a cause from existing log IDs. It becomes the primary only when no rule cause is `confirmed` or `probable`. When it agrees with a rule cause, its text is only appended as commentary. |
| Status (`confirmed`/`probable`/`hypothesis`) | ✅ computed, for model findings too | LLM findings are at most `probable` (≥ 2 error-level log lines), never `confirmed` |
| Commands | ✅ catalog only | May **select** catalog IDs; cannot write text |
| Citations and quotes | ✅ resolved by code from IDs | Cannot write them |
| Incident title and summary | ✅ always written by code (a fixed template when the cause is a model hypothesis) | Never used |
| Free-text reasoning | — | Shown with the label *"Model commentary, not verified against the evidence"*; command-like text is rejected |

### 3.1 The LLM call

`pipeline/reason.py` makes one Messages API call:

- model `claude-opus-5-5`, overridable with `SENTINEL_MODEL`;
- adaptive thinking, `output_config` with effort `high` and a JSON schema;
- streaming, then `get_final_message()`;
- server-side fallbacks (beta `server-side-fallback-2026-07-01`).

The untrusted data is wrapped in an `<untrusted_data_<random nonce>>` block. Logs cannot predict the nonce, so they cannot close the block.

**Every failure falls back to the deterministic report**: no key, a network error, a refusal, `max_tokens`, a schema violation, or a daily cap reached. `generation.fallback_reason` records why.

> **Untested:** LLM mode has not been tested against the real API in this project. Every published number comes from offline mode. The merge logic is exercised by an adversarial fake model in the test suite (`test_adversarial_llm_output_is_neutralised` and related tests).

## 4. Data flow through the services

```mermaid
sequenceDiagram
  autonumber
  participant B as Browser
  participant W as Next.js proxy<br/>/api/v1/[...path]
  participant E as Engine (FastAPI)
  participant S as SQLite
  participant C as Claude (optional)
  B->>W: POST /api/v1/triage (multipart logs)<br/>cookie sentinel_sid (httpOnly, SameSite=Strict)
  W->>W: route allowlist · Origin check · body cap
  W->>E: + X-API-Key (server-side) + X-Sentinel-Session
  E->>E: auth (constant time) · rate limit · body limit
  E->>E: deterministic pipeline (stages 1–6)
  opt mode=auto and key and under daily cap
    E->>C: ID-labelled context in a nonce block
    C-->>E: IDs + commentary (JSON schema)
  end
  E->>E: validate, merge, assemble IncidentReport
  E->>S: store report + source lines (owner-scoped, retention)
  E-->>W: IncidentReport JSON
  W-->>B: JSON (Cache-Control: no-store)
```

- **`report_id`** is a SHA-256 over the engine version, prompt version, mode, log files and runbooks, truncated to 128 bits. The same input always gives the same ID and, offline, the same report. The eval's `deterministic` check verifies this.
- **Storage:** one SQLite file holds reports with their source text, uploaded runbooks (`runbooks_v2`, per owner) and the LLM response cache. Old reports are pruned (`SENTINEL_RETENTION_DAYS`, `SENTINEL_MAX_REPORTS`).
- **Sources endpoint:** `GET /reports/{id}/sources` returns the exact lines and sections behind every citation. The UI's evidence drawer uses it.

## 5. Component responsibilities

| Component | Path | Responsibility |
|---|---|---|
| Engine orchestration | `engine/sentinel/engine.py` | Runs the pipeline, computes status and severity, merges and validates LLM output, writes title and summary |
| Pipeline stages | `engine/sentinel/pipeline/` | `parse`, `sanitize`, `detect`, `runbooks`, `retrieve`, `risk`, `reason`, `models` |
| Rules | `engine/sentinel/rules/signatures.yaml` | 19 failure signatures (regex, category, role, severity, optional "requires" correlation) |
| Prompt | `engine/sentinel/prompts/triage_v1.md` | Versioned system prompt; `generation.prompt_version` |
| Schema | `engine/sentinel/schema/` | Pydantic models and the exported JSON Schema |
| Service | `engine/sentinel/service.py` | Decoding uploads, LLM budget, samples, source extraction |
| API | `engine/sentinel/api.py` | FastAPI routes, auth guard, rate limits, body limits, security headers |
| Store | `engine/sentinel/store.py` | SQLite persistence, owner scoping, pruning, LLM daily counts |
| CLI | `engine/sentinel/cli.py` | `triage`, `eval`, `heldout`, `serve`, `schema` |
| Evaluation | `engine/sentinel/evaluate.py` | Scenario scoring, independent citation re-check, held-out probes |
| Web proxy | `web/app/api/v1/[...path]/route.ts` | Holds the engine token server-side, session cookie, route allowlist, CSRF Origin check |
| Web UI | `web/app/`, `web/components/` | Landing film (Three.js, data from `web/lib/film.json`), console, evidence drawer, shareable report pages |
| Datasets | `scripts/generate_datasets.py` | Seeded, fixed-clock generator for samples and eval scenarios |

## 6. Design decisions

1. **The model cannot author facts.** Commands, citations and quotes are produced by code and selected by ID. Native API citations can't be combined with structured outputs, so citations are ID-based and resolved by code.
2. **Status and severity are computed by rules**, not taken from the model's confidence.
3. **Trust levels on runbooks.** Bundled runbooks can confirm a cause; uploaded runbooks can only suggest steps, and every one of their commands needs approval.
4. **Lexical retrieval** (BM25 + tags) instead of embeddings. It is deterministic, works offline and is explainable. The cost is lower recall on unusual wording; see [EVALUATION.md](EVALUATION.md).
5. **Fail safe.** When nothing qualifies, the report says `undetermined` and emits no commands, rather than guessing.
6. **SQLite only.** One file and no external services. Rate limits and caps are per process (see the limits in [SECURITY.md](SECURITY.md)).
