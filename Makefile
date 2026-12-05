.PHONY: up down local install test lint eval e2e schema datasets film

up:            ## Start the full stack with Docker Compose
	docker compose up --build

down:
	docker compose down

local:         ## Start without Docker
	./start.sh --local

install:
	python3 -m venv .venv && . .venv/bin/activate && pip install -e "engine[dev]"
	cd web && npm ci

test:          ## Engine unit/contract/injection tests + offline eval
	cd engine && ruff check . && pytest -q

lint:
	cd engine && ruff check .
	cd web && npm run typecheck

eval:          ## Offline evaluation over eval/scenarios -> eval/report.md
	cd engine && sentinel eval --mode offline --out ../eval/report.md --json-out ../eval/report.json
	cd engine && sentinel heldout --out ../eval/heldout/report.md --json-out ../eval/heldout/report.json

e2e:           ## Playwright E2E (requires the stack running on :3000)
	cd web && npm run test:e2e

schema:        ## Re-export JSON Schemas
	cd engine && python -m sentinel.schema.export

datasets:      ## Regenerate the deterministic evaluation scenarios
	python3 scripts/generate_datasets.py

film:          ## Refresh the landing-film numbers from a real engine run
	python3 scripts/film_snapshot.py
