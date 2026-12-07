"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import { SeverityBadge, StatusBadge } from "@/components/report/badges";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api";
import type { IncidentReport, ReportSummary } from "@/lib/types";
import { fmtTime } from "@/lib/utils";

const ID = /^[0-9a-f]{32}$/;

function primary(r: IncidentReport) {
  return r.findings.find((f) => f.id === r.root_cause.primary_finding_id) ?? null;
}

function Side({ r }: { r: IncidentReport }) {
  const p = primary(r);
  const suspects = r.investigation?.suspects ?? [];
  return (
    <div className="space-y-3 text-sm">
      <div>
        <Link href={`/reports/${r.report_id}`} className="font-display text-xl leading-tight text-ink underline-offset-2 hover:underline">
          {r.incident.title}
        </Link>
        <div className="mt-1 text-[11px] text-dim">{fmtTime(r.generated_at)}</div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <SeverityBadge severity={r.incident.severity} />
        <StatusBadge status={r.root_cause.status} />
      </div>
      <div>
        <div className="label text-dim">Root cause</div>
        <p className="mt-1 text-ink">{p ? p.statement : "No root cause met the evidence bar."}</p>
        {p?.category && <div className="mt-1 font-mono text-[11px] text-dim">{p.category}</div>}
      </div>
      <div>
        <div className="label text-dim">Ranked suspects</div>
        <ol className="mt-1 space-y-0.5">
          {suspects.slice(0, 3).map((s) => (
            <li key={s.service} className="text-ink">
              {s.rank}. {s.service} <span className="text-[11px] text-dim">score {s.score}</span>
            </li>
          ))}
          {suspects.length === 0 && <li className="text-dim">—</li>}
        </ol>
      </div>
      <dl className="grid grid-cols-3 gap-2 border-t border-rule pt-2 text-center">
        {[
          [r.findings.length, "findings"],
          [r.remediation_checklist.length, "steps"],
          [r.security.injection_flags.length, "injections"],
        ].map(([v, l]) => (
          <div key={l as string}>
            <dd className="font-display text-2xl leading-none text-ink">{v}</dd>
            <dt className="label text-dim">{l}</dt>
          </div>
        ))}
      </dl>
    </div>
  );
}

export function Compare() {
  const params = useSearchParams();
  const router = useRouter();
  const a = params.get("a") ?? "";
  const b = params.get("b") ?? "";
  const [history, setHistory] = useState<ReportSummary[]>([]);
  const [ra, setRa] = useState<IncidentReport | null>(null);
  const [rb, setRb] = useState<IncidentReport | null>(null);
  const [sim, setSim] = useState<number | null | undefined>(undefined);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.reports(200).then(setHistory).catch(() => {});
  }, []);
  useEffect(() => {
    setError(null);
    setRa(null);
    setRb(null);
    if (ID.test(a)) api.report(a).then(setRa).catch((e) => setError(String(e)));
    if (ID.test(b)) api.report(b).then(setRb).catch((e) => setError(String(e)));
  }, [a, b]);
  useEffect(() => {
    setSim(undefined);
    if (!ID.test(a) || !ID.test(b)) return;
    api
      .similar(a)
      .then((d) => setSim(d.items.find((x) => x.report_id === b)?.similarity ?? null))
      .catch(() => setSim(null));
  }, [a, b]);

  const pick = (key: "a" | "b", id: string) => {
    const q = new URLSearchParams(params.toString());
    if (id) q.set(key, id);
    else q.delete(key);
    router.replace(`/compare?${q.toString()}`);
  };

  const svcA = new Set(ra?.incident.affected_services ?? []);
  const svcB = new Set(rb?.incident.affected_services ?? []);
  const shared = [...svcA].filter((s) => svcB.has(s));

  const Picker = ({ k, value }: { k: "a" | "b"; value: string }) => (
    <select
      value={value}
      onChange={(e) => pick(k, e.target.value)}
      aria-label={`Report ${k.toUpperCase()}`}
      className="w-full border border-ink/70 bg-paper px-2 py-1.5 text-xs"
      data-testid={`compare-pick-${k}`}
    >
      <option value="">Choose a report…</option>
      {history.map((h) => (
        <option key={h.report_id} value={h.report_id}>
          {h.severity} · {h.title} · {fmtTime(h.created_at)}
        </option>
      ))}
    </select>
  );

  return (
    <main className="mx-auto max-w-[1300px] space-y-5 px-4 py-6 sm:px-5">
      <header>
        <h1 className="font-display text-3xl leading-tight text-ink">Compare</h1>
        <p className="mt-1 text-sm text-dim">Put two investigations from this session side by side: is this the same failure again, or something new?</p>
      </header>
      {error && <p className="border border-red-ink p-2 text-xs text-red-ink">{error}</p>}
      {history.length === 0 && (
        <p className="text-sm text-dim" data-testid="compare-empty">
          No reports in this session yet. Run a few <Link href="/samples" className="underline">samples</Link> first.
        </p>
      )}

      {ra && rb && (
        <Card data-testid="compare-overlap">
          <CardHeader>
            <CardTitle code="00">Overlap</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-4 text-sm sm:grid-cols-3">
            <div>
              <div className="label text-dim">Same root-cause category</div>
              <div className="mt-1 text-ink" data-testid="compare-same-category">
                {primary(ra)?.category && primary(ra)?.category === primary(rb)?.category ? "yes" : "no"}
              </div>
            </div>
            <div>
              <div className="label text-dim">Shared services</div>
              <div className="mt-1 flex flex-wrap gap-1">
                {shared.length ? shared.map((s) => <Badge key={s} tone="outline">{s}</Badge>) : <span className="text-dim">none</span>}
              </div>
            </div>
            <div>
              <div className="label text-dim">Incident-memory similarity</div>
              <div className="mt-1 text-ink" data-testid="compare-similarity">
                {sim === undefined ? "…" : sim === null ? "below threshold / not remembered" : `${Math.round(sim * 100)}%`}
              </div>
            </div>
          </CardContent>
        </Card>
      )}

      <div className="grid gap-5 md:grid-cols-2">
        {(["a", "b"] as const).map((k) => {
          const r = k === "a" ? ra : rb;
          return (
            <Card key={k} data-testid={`compare-side-${k}`}>
              <CardHeader>
                <CardTitle code={k.toUpperCase()}>Report {k.toUpperCase()}</CardTitle>
              </CardHeader>
              <CardContent className="space-y-4">
                <Picker k={k} value={k === "a" ? a : b} />
                {r ? <Side r={r} /> : <p className="text-sm text-dim">Pick a report.</p>}
              </CardContent>
            </Card>
          );
        })}
      </div>
    </main>
  );
}
