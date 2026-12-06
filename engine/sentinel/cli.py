"""SENTINEL AI command-line interface."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from sentinel.config import get_settings

app = typer.Typer(help="SENTINEL AI incident triage engine", no_args_is_help=True, add_completion=False)


@app.command()
def triage(
    logs: Annotated[list[Path], typer.Argument(help="Log files or directories of log files", exists=True)],
    runbooks: Annotated[Path | None, typer.Option(help="Directory of bundled (trusted) runbooks")] = None,
    upload_runbook: Annotated[list[Path] | None, typer.Option(help="Extra runbook treated as untrusted")] = None,
    offline: Annotated[bool, typer.Option(help="Never call the LLM (deterministic mode)")] = False,
    out: Annotated[Path | None, typer.Option(help="Write the JSON report to this file")] = None,
):
    """Triage log files and print a schema-valid JSON incident report."""
    from sentinel.engine import TriageEngine, report_json
    from sentinel.pipeline.reason import Reasoner
    from sentinel.pipeline.runbooks import load_runbook_dir, parse_runbook
    from sentinel.store import Store

    s = get_settings()
    files: dict[str, str] = {}
    for p in logs:
        for f in ([p] if p.is_file() else sorted(x for x in p.iterdir() if x.is_file())):
            files[f.name] = f.read_text(errors="replace")
    uploaded = [parse_runbook(p.name, p.read_text(), trust="uploaded") for p in (upload_runbook or [])]
    engine = TriageEngine(load_runbook_dir(runbooks or s.runbook_dir), reasoner=Reasoner(model=s.model),
                          llm_cache=Store(s.db_path), analyzer=s.analyzer)
    report = engine.run(files, uploaded, mode="offline" if offline else s.mode)
    text = report_json(report)
    if out:
        out.write_text(text + "\n")
        typer.echo(f"report written to {out} ({report.incident.severity}: {report.incident.title})", err=True)
    else:
        typer.echo(text)


@app.command("eval")
def evaluate(
    scenarios: Annotated[Path | None, typer.Option(help="Scenario directory")] = None,
    runbooks: Annotated[Path | None, typer.Option(help="Runbook directory")] = None,
    mode: Annotated[str, typer.Option(help="offline | auto (auto uses Claude when a key is set)")] = "offline",
    out: Annotated[Path | None, typer.Option(help="Write a Markdown report here")] = None,
    json_out: Annotated[Path | None, typer.Option(help="Write metrics JSON here")] = None,
):
    """Run the evaluation suite; exit code 1 if any scenario fails."""
    from sentinel.engine import TriageEngine
    from sentinel.evaluate import markdown_report, run_eval
    from sentinel.pipeline.reason import Reasoner
    from sentinel.pipeline.runbooks import load_runbook_dir
    from sentinel.store import Store

    s = get_settings()
    engine = TriageEngine(load_runbook_dir(runbooks or s.runbook_dir),
                          reasoner=Reasoner(model=s.model) if mode == "auto" else None,
                          llm_cache=Store(s.db_path), analyzer=s.analyzer)
    results, metrics = run_eval(scenarios or s.scenarios_dir, runbooks or s.runbook_dir, engine, mode=mode)
    md = markdown_report(results, metrics, mode)
    typer.echo(md)
    if out:
        out.write_text(md)
    if json_out:
        json_out.write_text(json.dumps({"mode": mode, "metrics": metrics, "scenarios": [
            {"id": r.id, "passed": r.passed, "checks": r.checks, "details": r.details} for r in results]}, indent=2))
    if not all(r.passed for r in results):
        raise typer.Exit(code=1)


@app.command("heldout")
def heldout(
    probes: Annotated[Path | None, typer.Option(help="Probe file")] = None,
    runbooks: Annotated[Path | None, typer.Option(help="Runbook directory")] = None,
    out: Annotated[Path | None, typer.Option(help="Write a Markdown report here")] = None,
    json_out: Annotated[Path | None, typer.Option(help="Write metrics JSON here")] = None,
):
    """Held-out detection probes (offline). Recall is reported, not enforced; exit 1 only on a safety failure:
    a wrong named cause, a named cause on benign noise, a command without a detected cause, or a citation error."""
    from sentinel.evaluate import heldout_markdown, run_heldout

    s = get_settings()
    rows, m = run_heldout(probes or s.scenarios_dir.parent / "heldout" / "probes.json", runbooks or s.runbook_dir)
    md = heldout_markdown(rows, m)
    typer.echo(md)
    if out:
        out.write_text(md)
    if json_out:
        json_out.write_text(json.dumps({"metrics": m, "probes": rows}, indent=2) + "\n")
    if m["wrong_cause_rate"] or m["false_positive_rate"] or m["commands_when_undetected"] or m["citation_errors"]:
        raise typer.Exit(code=1)


@app.command("benchmark")
def benchmark(
    runbooks: Annotated[Path | None, typer.Option(help="Runbook directory")] = None,
    out: Annotated[Path | None, typer.Option(help="Write a Markdown report here")] = None,
    json_out: Annotated[Path | None, typer.Option(help="Write metrics JSON here")] = None,
    analyzers: Annotated[str, typer.Option(help="Comma-separated analyzers to compare")] = "rules,behavioral",
    sets: Annotated[str, typer.Option(help="development, held-out, held-out-2 (comma-separated)")] = "development,held-out,held-out-2",
):
    """Incident-level benchmark on the development set and the frozen held-out set (offline): detection
    precision/recall, false positives on healthy logs, root-cause top-1/top-3, time to detection, calibration."""
    from sentinel.benchmark import benchmark_markdown, run_benchmark
    from sentinel.engine import TriageEngine
    from sentinel.pipeline.runbooks import load_runbook_dir

    s = get_settings()
    rb = runbooks or s.runbook_dir
    all_sets = {"development": s.scenarios_dir, "held-out": s.scenarios_dir.parent / "heldout" / "scenarios",
                "held-out-2": s.scenarios_dir.parent / "heldout2" / "scenarios"}
    chosen = {x.strip() for x in sets.split(",")}
    sets = {k: v for k, v in all_sets.items() if k in chosen}
    results = {}
    for analyzer in analyzers.split(","):
        engine = TriageEngine(load_runbook_dir(rb), analyzer=analyzer.strip())
        for name, path in sets.items():
            results[f"{name} · {analyzer.strip()}"] = run_benchmark(path, rb, engine=engine)
    md = benchmark_markdown(results, "SENTINEL incident benchmark (offline)")
    typer.echo(md)
    if out:
        out.write_text(md)
    if json_out:
        json_out.write_text(json.dumps({n: {"metrics": m, "scenarios": rows} for n, (rows, m) in results.items()},
                                       indent=2) + "\n")


@app.command()
def serve(host: str = "0.0.0.0", port: int = 8000):
    """Start the REST API (OpenAPI docs at /docs)."""
    import uvicorn

    uvicorn.run("sentinel.api:app", host=host, port=port)


@app.command()
def schema():
    """Print the IncidentReport JSON Schema."""
    from sentinel.schema.export import report_schema

    typer.echo(json.dumps(report_schema(), indent=2))


if __name__ == "__main__":
    app()
