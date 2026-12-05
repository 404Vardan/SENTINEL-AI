# SENTINEL-AI
SENTINEL AI: an AI incident triage engine. It reads noisy production logs and Markdown runbooks, then produces schema-valid JSON incident reports with cited root causes and remediation checklists. Every command is copied word for word from a runbook, it resists prompt injection, and it works offline.

> **Status:** under active development for PromptWars X Kaizen Avenir. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full design.

## Repository layout

| Path | Contents |
|---|---|
| `engine/` | Python triage engine (FastAPI, CLI, pipeline) |
| `engine/sentinel/schema/` | Pydantic models and exported JSON Schemas (`report.schema.json`, `llm_output.schema.json`) |
| `data/samples/runbooks/` | Bundled Markdown runbooks |
| `data/samples/logs/` | Sample incident logs |
| `eval/scenarios/` | Reproducible evaluation scenarios with ground truth |
| `scripts/generate_datasets.py` | Deterministic dataset generator |
