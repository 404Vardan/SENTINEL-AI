"use client";

import { Trash2 } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";

import { SeverityBadge, StatusBadge } from "@/components/report/badges";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api";
import type { ReportSummary, Severity, Status } from "@/lib/types";
import { fmtTime } from "@/lib/utils";

const SEVERITIES: Severity[] = ["SEV1", "SEV2", "SEV3", "SEV4"];

export function Incidents() {
  const [items, setItems] = useState<ReportSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<Severity | "all">("all");
  const [query, setQuery] = useState("");

  const load = useCallback(() => {
    api
      .reports(200)
      .then((r) => {
        setItems(r);
        setError(null);
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);
  useEffect(load, [load]);

  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    (items ?? []).forEach((r) => (c[r.severity] = (c[r.severity] ?? 0) + 1));
    return c;
  }, [items]);

  const shown = (items ?? []).filter(
    (r) => (filter === "all" || r.severity === filter) && (!query.trim() || r.title.toLowerCase().includes(query.trim().toLowerCase())),
  );

  const remove = async (id: string) => {
    if (!window.confirm("Delete this report and its stored sources from your session?")) return;
    try {
      await api.deleteReport(id);
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <main className="mx-auto max-w-[1200px] space-y-5 px-4 py-6 sm:px-5">
      <header>
        <h1 className="font-display text-3xl leading-tight text-ink">Incidents</h1>
        <p className="mt-1 text-sm text-dim">
          Every investigation this browser session has run. Reports are private to the session; healthy runs (SEV4) are listed but not
          remembered for similarity search.
        </p>
      </header>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4" data-testid="incident-counts">
        {SEVERITIES.map((s) => (
          <button
            key={s}
            onClick={() => setFilter(filter === s ? "all" : s)}
            aria-pressed={filter === s}
            className={`border p-3 text-left ${filter === s ? "border-ink bg-ink text-paper" : "border-ink/70 bg-sheet text-ink"}`}
          >
            <div className="label opacity-80">{s}</div>
            <div className="font-display text-3xl leading-none">{counts[s] ?? 0}</div>
          </button>
        ))}
      </div>

      <Card>
        <CardHeader>
          <CardTitle code="01">History</CardTitle>
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Filter by title"
            aria-label="Filter incidents by title"
            className="w-48 border border-ink/70 bg-paper px-2 py-1 text-xs"
            data-testid="incident-search"
          />
        </CardHeader>
        <CardContent className="p-0">
          {error && <p className="m-4 border border-red-ink p-2 text-xs text-red-ink">{error}</p>}
          {!items && !error && <p className="p-4 text-sm text-dim">Loading…</p>}
          {items && items.length === 0 && (
            <p className="p-4 text-sm text-dim" data-testid="incidents-empty">
              No investigations yet. <Link href="/dashboard" className="underline">Open the console</Link> and run a sample or upload logs.
            </p>
          )}
          {items && items.length > 0 && (
            <div className="overflow-x-auto">
              <table className="w-full text-sm" data-testid="incident-table">
                <thead>
                  <tr className="border-b border-rule text-left">
                    <th className="label px-4 py-2 font-normal text-dim">When</th>
                    <th className="label px-2 py-2 font-normal text-dim">Incident</th>
                    <th className="label px-2 py-2 font-normal text-dim">Severity</th>
                    <th className="label px-2 py-2 font-normal text-dim">Root cause</th>
                    <th className="label px-2 py-2 font-normal text-dim">Mode</th>
                    <th className="px-4 py-2" />
                  </tr>
                </thead>
                <tbody>
                  {shown.map((r) => (
                    <tr key={r.report_id} className="border-b border-rule last:border-0" data-testid="incident-row">
                      <td className="whitespace-nowrap px-4 py-2 text-xs text-dim">{fmtTime(r.created_at)}</td>
                      <td className="max-w-[420px] px-2 py-2">
                        <Link href={`/reports/${r.report_id}`} className="block truncate text-ink underline-offset-2 hover:underline">
                          {r.title}
                        </Link>
                        <div className="text-[11px] text-dim">{r.source}</div>
                      </td>
                      <td className="px-2 py-2">
                        <SeverityBadge severity={r.severity} />
                      </td>
                      <td className="px-2 py-2">
                        <StatusBadge status={r.root_cause_status as Status | "undetermined"} />
                      </td>
                      <td className="px-2 py-2">
                        <Badge tone="neutral">{r.mode === "llm_assisted" ? "AI-assisted" : "Deterministic"}</Badge>
                      </td>
                      <td className="px-4 py-2 text-right">
                        <Button size="sm" variant="outline" onClick={() => remove(r.report_id)} aria-label={`Delete ${r.title}`} data-testid="incident-delete">
                          <Trash2 className="h-3 w-3" />
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {shown.length === 0 && <p className="p-4 text-sm text-dim">No incident matches the filter.</p>}
            </div>
          )}
        </CardContent>
      </Card>
    </main>
  );
}
