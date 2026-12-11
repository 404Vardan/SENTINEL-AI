"use client";

import { ArrowLeft, FileUp, Loader2, Play, Upload, X } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { SeverityBadge } from "@/components/report/badges";
import { ReportView } from "@/components/report/ReportView";
import { Button } from "@/components/ui/button";
import { api, type Mode } from "@/lib/api";
import type { Health, IncidentReport, ReportSummary, Sample, Sources } from "@/lib/types";
import { cn, fmtTime } from "@/lib/utils";

const LOG_ACCEPT = ".log,.txt,.jsonl,.json,.out";

function fmtSize(n: number) {
  return n < 1024 ? `${n} B` : n < 1024 * 1024 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`;
}

function Chip({ name, untrusted, onRemove }: { name: string; untrusted?: boolean; onRemove: () => void }) {
  return (
    <span
      className={cn(
        "inline-flex max-w-[260px] items-center gap-1.5 border px-2 py-1 text-xs",
        untrusted ? "border-amber-ink text-amber-ink" : "border-ink/60 bg-paper text-ink",
      )}
      title={untrusted ? `${name} (untrusted runbook)` : name}
    >
      <span className="truncate">{name}</span>
      <button onClick={onRemove} aria-label={`Remove ${name}`} className="shrink-0 text-dim hover:text-red-ink">
        <X className="h-3 w-3" />
      </button>
    </span>
  );
}

export function Dashboard() {
  const params = useSearchParams();
  const [health, setHealth] = useState<Health | null>(null);
  const [healthErr, setHealthErr] = useState<string | null>(null);
  const [samples, setSamples] = useState<Sample[]>([]);
  const [history, setHistory] = useState<ReportSummary[]>([]);
  const [mode, setMode] = useState<Mode>("auto");
  const [logs, setLogs] = useState<File[]>([]);
  const [runbooks, setRunbooks] = useState<File[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [report, setReport] = useState<IncidentReport | null>(null);
  const [sources, setSources] = useState<Sources | null>(null);
  const [drag, setDrag] = useState(false);
  const autoRan = useRef(false);

  const refresh = useCallback(() => {
    api.reports().then(setHistory).catch(() => {});
  }, []);

  const show = useCallback(
    async (r: IncidentReport) => {
      setReport(r);
      setSources(null);
      try {
        setSources(await api.sources(r.report_id));
      } catch {
        /* evidence viewer falls back to quotes */
      }
      refresh();
    },
    [refresh],
  );

  const run = useCallback(
    async (label: string, fn: () => Promise<IncidentReport>) => {
      setBusy(label);
      setError(null);
      try {
        await show(await fn());
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e));
      } finally {
        setBusy(null);
      }
    },
    [show],
  );

  useEffect(() => {
    api.health().then(setHealth).catch((e) => setHealthErr(String(e)));
    api.samples().then(setSamples).catch(() => {});
    refresh();
  }, [refresh]);

  useEffect(() => {
    const s = params.get("sample");
    if (s && !autoRan.current && samples.some((x) => x.id === s)) {
      autoRan.current = true;
      run(s, () => api.triageSample(s, mode));
    }
  }, [params, samples, mode, run]);

  const onDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDrag(false);
    const files = Array.from(e.dataTransfer.files);
    setLogs((l) => [...l, ...files.filter((f) => !/\.(md|markdown)$/i.test(f.name))]);
    setRunbooks((r) => [...r, ...files.filter((f) => /\.(md|markdown)$/i.test(f.name))]);
  };

  const reset = () => {
    setReport(null);
    setSources(null);
    setError(null);
    setLogs([]);
    setRunbooks([]);
    window.scrollTo({ top: 0 });
  };

  if (report)
    return (
      <main className="mx-auto max-w-[1400px] px-4 pb-10 sm:px-6" aria-live="polite">
        <div className="flex flex-wrap items-center gap-3 border-b border-rule py-3 text-xs text-dim">
          <Button variant="outline" size="sm" onClick={reset} data-testid="new-investigation">
            <ArrowLeft className="h-3.5 w-3.5" /> New investigation
          </Button>
          <span className="truncate">
            {report.input.log_files.length} file(s): {report.input.log_files.join(", ")}
          </span>
          <Link href="/incidents" className="ml-auto hover:text-ink">
            All incidents →
          </Link>
        </div>
        <ReportView report={report} sources={sources} />
      </main>
    );

  const totalSize = [...logs, ...runbooks].reduce((n, f) => n + f.size, 0);

  return (
    <main className="mx-auto max-w-[1100px] px-4 py-10 sm:px-6" aria-live="polite">
      <header className="mb-8">
        <div className="label text-red-ink">New investigation</div>
        <h1 className="mt-2 font-display text-5xl uppercase leading-[0.9] text-ink sm:text-6xl">
          Drop the logs. <span className="text-red-ink">Get the cause.</span>
        </h1>
        <p className="mt-3 max-w-xl text-sm text-dim">
          Upload production logs or pick a sample. You get a cited root cause, a verified remediation checklist and a strict JSON report.
        </p>
      </header>

      {error && (
        <p className="mb-6 border-2 border-red-ink p-3 text-sm text-red-ink" role="alert">
          {error}
        </p>
      )}

      {busy ? (
        <div className="flex min-h-[320px] flex-col items-center justify-center gap-4 border border-ink/70 bg-sheet p-10 text-center" data-testid="busy">
          <Loader2 className="h-6 w-6 animate-spin text-ink" />
          <div className="label text-ink">Investigating{busy !== "upload" ? ` ${busy.replace(/_/g, " ")}` : ""}</div>
          <p className="max-w-md text-xs text-dim">Parsing logs, learning baselines, detecting anomalies, retrieving runbooks and verifying every citation…</p>
        </div>
      ) : (
        <section className="border border-ink/70 bg-sheet">
          <label
            onDragOver={(e) => {
              e.preventDefault();
              setDrag(true);
            }}
            onDragLeave={() => setDrag(false)}
            onDrop={onDrop}
            className={cn(
              "m-4 flex cursor-pointer flex-col items-center justify-center border border-dashed px-6 py-12 text-center transition-colors",
              drag ? "border-red bg-paper" : "border-ink/60 hover:bg-paper",
            )}
          >
            <Upload className="mb-3 h-6 w-6 text-ink" aria-hidden />
            <span className="label font-medium text-ink">Drop log files here or click to browse</span>
            <span className="mt-1.5 text-xs text-dim">.log .txt .jsonl .json · Markdown files are added as untrusted runbooks</span>
            <input
              type="file"
              multiple
              accept={LOG_ACCEPT}
              className="sr-only"
              data-testid="log-input"
              onChange={(e) => {
                const files = Array.from(e.target.files ?? []);
                setLogs((l) => [...l, ...files.filter((f) => !/\.(md|markdown)$/i.test(f.name))]);
                setRunbooks((r) => [...r, ...files.filter((f) => /\.(md|markdown)$/i.test(f.name))]);
                e.target.value = "";
              }}
            />
          </label>

          {(logs.length > 0 || runbooks.length > 0) && (
            <div className="mx-4 mb-4" data-testid="file-chips">
              <div className="mb-2 flex items-center justify-between text-[11px] text-dim">
                <span>
                  {logs.length} log file(s){runbooks.length ? ` · ${runbooks.length} runbook(s)` : ""} · {fmtSize(totalSize)}
                </span>
                <button
                  onClick={() => {
                    setLogs([]);
                    setRunbooks([]);
                  }}
                  className="hover:text-red-ink"
                >
                  Clear all
                </button>
              </div>
              <div className="flex max-h-32 flex-wrap gap-1.5 overflow-y-auto">
                {logs.map((f, i) => (
                  <Chip key={"l" + f.name + i} name={f.name} onRemove={() => setLogs(logs.filter((_, j) => j !== i))} />
                ))}
                {runbooks.map((f, i) => (
                  <Chip key={"r" + f.name + i} name={f.name} untrusted onRemove={() => setRunbooks(runbooks.filter((_, j) => j !== i))} />
                ))}
              </div>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-3 border-t border-rule px-4 py-3">
            <div className="flex border border-ink" role="radiogroup" aria-label="Analysis mode">
              {(["auto", "offline"] as Mode[]).map((m) => (
                <button
                  key={m}
                  role="radio"
                  aria-checked={mode === m}
                  onClick={() => setMode(m)}
                  className={cn("label px-3 py-1.5", mode === m ? "bg-ink text-paper" : "text-dim hover:text-ink")}
                >
                  {m === "auto" ? "AI-assisted" : "Deterministic"}
                </button>
              ))}
            </div>
            <label className="flex cursor-pointer items-center gap-1.5 text-xs text-dim hover:text-ink">
              <FileUp className="h-3.5 w-3.5" aria-hidden /> Add runbooks
              <input
                type="file"
                multiple
                accept=".md,.markdown"
                className="sr-only"
                onChange={(e) => {
                  setRunbooks((r) => [...r, ...Array.from(e.target.files ?? [])]);
                  e.target.value = "";
                }}
              />
            </label>
            <span className="text-[11px] text-dim" data-testid="engine-status">
              {healthErr
                ? "API unreachable"
                : health
                  ? `engine v${health.version} · ${health.llm_available ? `Claude ready` : "offline: no API key, deterministic only"}`
                  : "connecting…"}
            </span>
            <Button className="ml-auto" disabled={!logs.length} onClick={() => run("upload", () => api.triageFiles(logs, runbooks, mode))} data-testid="analyse">
              <Play className="h-4 w-4" /> Analyse {logs.length ? `${logs.length} file(s)` : ""}
            </Button>
          </div>
        </section>
      )}

      <section className="mt-12">
        <div className="mb-3 flex items-baseline justify-between border-b border-rule pb-2">
          <h2 className="label font-medium text-ink">Or try a sample incident</h2>
          <Link href="/samples" className="text-xs text-dim hover:text-ink">
            Details →
          </Link>
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {samples.map((s) => (
            <button
              key={s.id}
              disabled={!!busy}
              onClick={() => run(s.id, () => api.triageSample(s.id, mode))}
              className="group border border-rule bg-sheet p-4 text-left transition-colors hover:border-ink disabled:opacity-50"
              data-testid={`sample-${s.id}`}
            >
              <div className="flex items-center justify-between text-sm font-medium text-ink">
                {s.id.replace(/_/g, " ")}
                <Play className="h-3.5 w-3.5 text-dim group-hover:text-red-ink" />
              </div>
              <div className="mt-1.5 text-xs leading-relaxed text-dim">{s.description}</div>
            </button>
          ))}
        </div>
      </section>

      {history.length > 0 && (
        <section className="mt-12">
          <div className="mb-3 flex items-baseline justify-between border-b border-rule pb-2">
            <h2 className="label font-medium text-ink">Recent in this session</h2>
            <Link href="/incidents" className="text-xs text-dim hover:text-ink">
              All incidents →
            </Link>
          </div>
          <ul>
            {history.slice(0, 5).map((h) => (
              <li key={h.report_id}>
                <Link href={`/reports/${h.report_id}`} className="flex items-center gap-3 border-b border-rule py-2.5 text-sm hover:bg-sheet">
                  <SeverityBadge severity={h.severity} />
                  <span className="min-w-0 flex-1 truncate text-ink">{h.title}</span>
                  <span className="shrink-0 text-[11px] text-dim">{fmtTime(h.created_at)}</span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </main>
  );
}
