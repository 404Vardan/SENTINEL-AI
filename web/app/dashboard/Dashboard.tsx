"use client";

import { FileUp, Loader2, Play, Upload, X } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { SeverityBadge } from "@/components/report/badges";
import { ReportView } from "@/components/report/ReportView";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { api, type Mode } from "@/lib/api";
import type { Health, IncidentReport, ReportSummary, Sample, Sources } from "@/lib/types";
import { cn } from "@/lib/utils";

const LOG_ACCEPT = ".log,.txt,.jsonl,.json,.out";

function FileList({ files, onRemove }: { files: File[]; onRemove: (i: number) => void }) {
  if (!files.length) return null;
  return (
    <ul className="mt-2 space-y-1">
      {files.map((f, i) => (
        <li key={f.name + i} className="flex items-center justify-between border border-rule bg-paper px-2 py-1 text-xs text-ink">
          <span className="truncate">{f.name}</span>
          <button onClick={() => onRemove(i)} aria-label={`Remove ${f.name}`} className="text-dim hover:text-red-ink">
            <X className="h-3 w-3" />
          </button>
        </li>
      ))}
    </ul>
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

  return (
    <main className="mx-auto grid max-w-[1600px] grid-cols-[minmax(0,1fr)] gap-5 px-4 py-6 sm:px-5 lg:grid-cols-[320px_minmax(0,1fr)]">
      <aside className="min-w-0 space-y-5">
        <Card>
          <CardHeader>
            <CardTitle code="A">Engine</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            {healthErr && <p className="border border-red-ink p-2 text-xs text-red-ink">API unreachable: {healthErr}</p>}
            {health && (
              <p className="text-xs text-ink" data-testid="engine-status">
                v{health.version} · {health.bundled_runbooks} runbooks ·{" "}
                {health.llm_available ? (
                  <span className="font-medium">Claude ready ({health.model})</span>
                ) : (
                  <span className="font-medium">offline (no API key)</span>
                )}
              </p>
            )}
            <div className="grid grid-cols-2 border border-ink" role="radiogroup" aria-label="Analysis mode">
              {(["auto", "offline"] as Mode[]).map((m) => (
                <button
                  key={m}
                  role="radio"
                  aria-checked={mode === m}
                  onClick={() => setMode(m)}
                  className={cn(
                    "label py-2",
                    mode === m ? "bg-ink text-paper" : "text-dim hover:text-ink",
                  )}
                >
                  {m === "auto" ? "AI-assisted" : "Deterministic"}
                </button>
              ))}
            </div>
            <p className="text-xs text-dim">AI-assisted falls back to deterministic automatically if Claude is unavailable.</p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle code="B">Investigate logs</CardTitle>
          </CardHeader>
          <CardContent>
            <label
              onDragOver={(e) => {
                e.preventDefault();
                setDrag(true);
              }}
              onDragLeave={() => setDrag(false)}
              onDrop={onDrop}
              className={cn(
                "flex cursor-pointer flex-col items-center justify-center border border-dashed p-6 text-center text-sm transition-colors",
                drag ? "border-red bg-paper" : "border-ink hover:bg-paper",
              )}
            >
              <Upload className="mb-2 h-5 w-5 text-ink" aria-hidden />
              <span className="label font-medium text-ink">Drop log files here</span>
              <span className="mt-1 text-xs text-dim">.log .txt .jsonl .json — .md files are added as runbooks</span>
              <input
                type="file"
                multiple
                accept={LOG_ACCEPT}
                className="sr-only"
                data-testid="log-input"
                onChange={(e) => setLogs((l) => [...l, ...Array.from(e.target.files ?? [])])}
              />
            </label>
            <FileList files={logs} onRemove={(i) => setLogs(logs.filter((_, j) => j !== i))} />
            <label className="mt-3 flex cursor-pointer items-center gap-2 text-xs text-dim hover:text-ink">
              <FileUp className="h-3.5 w-3.5" aria-hidden /> Add extra runbooks (untrusted)
              <input
                type="file"
                multiple
                accept=".md,.markdown"
                className="sr-only"
                onChange={(e) => setRunbooks((r) => [...r, ...Array.from(e.target.files ?? [])])}
              />
            </label>
            <FileList files={runbooks} onRemove={(i) => setRunbooks(runbooks.filter((_, j) => j !== i))} />
            <Button className="mt-4 w-full" disabled={!logs.length || !!busy} onClick={() => run("upload", () => api.triageFiles(logs, runbooks, mode))}>
              {busy === "upload" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />} Analyse
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle code="C">Sample incidents</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {samples.map((s) => (
              <button
                key={s.id}
                disabled={!!busy}
                onClick={() => run(s.id, () => api.triageSample(s.id, mode))}
                className="w-full border border-rule bg-paper p-2.5 text-left hover:border-ink disabled:opacity-50"
                data-testid={`sample-${s.id}`}
              >
                <div className="flex items-center justify-between text-xs font-medium text-ink">
                  {s.id}
                  {busy === s.id && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                </div>
                <div className="mt-0.5 text-xs text-dim">{s.description}</div>
              </button>
            ))}
          </CardContent>
        </Card>

        {history.length > 0 && (
          <Card>
            <CardHeader>
              <CardTitle code="D">Recent reports</CardTitle>
            </CardHeader>
            <CardContent className="space-y-1.5">
              {history.slice(0, 8).map((h) => (
                <Link
                  key={h.report_id}
                  href={`/reports/${h.report_id}`}
                  className="block border-b border-rule px-1 py-2 last:border-b-0 hover:bg-paper"
                >
                  <div className="truncate text-xs text-ink">{h.title}</div>
                  <div className="mt-1 flex items-center gap-2 text-[11px] text-dim">
                    <SeverityBadge severity={h.severity} /> {h.mode === "llm_assisted" ? "AI-assisted" : "deterministic"}
                  </div>
                </Link>
              ))}
            </CardContent>
          </Card>
        )}
      </aside>

      <section aria-live="polite" className="min-w-0">
        {error && (
          <Card className="mb-5 border-2 border-red-ink">
            <CardContent className="text-sm text-red-ink" role="alert">{error}</CardContent>
          </Card>
        )}
        {busy && !report && (
          <Card>
            <CardContent className="label flex items-center gap-3 text-ink">
              <Loader2 className="h-4 w-4 animate-spin" /> Parsing logs, detecting anomalies, retrieving runbooks, verifying citations…
            </CardContent>
          </Card>
        )}
        {report ? (
          <ReportView report={report} sources={sources} />
        ) : (
          !busy && (
            <Card>
              <CardContent className="flex min-h-[60vh] flex-col justify-end gap-4 p-8">
                <div className="label text-red-ink">§00 — no incident loaded</div>
                <h1 className="font-display text-6xl uppercase leading-[0.9] text-ink sm:text-8xl">
                  Drop the logs.
                  <br />
                  <span className="text-red-ink">Get the cause.</span>
                </h1>
                <p className="max-w-md text-sm text-dim">
                  Upload production logs or pick a sample incident. SENTINEL returns a cited root cause, a verified remediation
                  checklist and a strict JSON report.
                </p>
              </CardContent>
            </Card>
          )
        )}
      </section>
    </main>
  );
}
