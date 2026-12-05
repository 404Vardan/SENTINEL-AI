## What and why

<!-- One or two sentences. Link the issue if there is one. -->

## How it was tested

<!-- Paste what you actually ran and its result. Do not claim tests you did not run. -->

- [ ] `cd engine && ruff check . && pytest -q`
- [ ] `make eval` (scenario suite and held-out probes; paste any metric that changed)
- [ ] `cd web && npm run typecheck && npm run build` (if the UI changed)
- [ ] `make e2e` against a running stack (if the UI or API changed)

## Invariants

- [ ] Commands still come only from runbooks, verbatim.
- [ ] Citations and quotes are still resolved by code from IDs.
- [ ] The model still cannot set status, title or summary.
- [ ] Docs and numbers in README / `docs/` updated if behaviour or metrics changed.
