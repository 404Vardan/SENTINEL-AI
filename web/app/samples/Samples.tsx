"use client";

import { Play } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api";
import bench from "@/lib/benchmark.json";
import type { Sample } from "@/lib/types";

type Scenario = { id: string; incident: boolean; detected: boolean; top: string[]; category: string | null; status: string; top1?: boolean; top3?: boolean };
const DEV = (bench.current as unknown as Record<string, { scenarios: Scenario[] }>)["development · behavioral"].scenarios;
const byId = Object.fromEntries(DEV.map((s) => [s.id, s]));

export function Samples() {
  const [samples, setSamples] = useState<Sample[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api
      .samples()
      .then(setSamples)
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  return (
    <main className="mx-auto max-w-[1300px] space-y-5 px-4 py-6 sm:px-5">
      <header>
        <h1 className="font-display text-3xl leading-tight text-ink">Samples</h1>
        <p className="mt-1 max-w-3xl text-sm text-dim">
          Bundled incident scenarios with noisy multi-service logs. Each card shows how the offline analyzer scored on it in the committed benchmark (these are
          development scenarios, used while building the engine), then runs it live.
        </p>
      </header>
      {error && <p className="border border-red-ink p-2 text-xs text-red-ink">{error}</p>}
      {!samples && !error && <p className="text-sm text-dim">Loading…</p>}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3" data-testid="sample-grid">
        {(samples ?? []).map((s, i) => {
          const b = byId[s.id];
          return (
            <Card key={s.id} className="flex flex-col" data-testid={`sample-card-${s.id}`}>
              <CardHeader>
                <CardTitle code={String(i + 1).padStart(2, "0")}>{s.id.replace(/_/g, " ")}</CardTitle>
                {b && (b.incident ? <Badge tone="outline">incident</Badge> : <Badge tone="ok">healthy</Badge>)}
              </CardHeader>
              <CardContent className="flex flex-1 flex-col gap-3">
                <p className="text-sm text-ink">{s.description}</p>
                <div className="flex flex-wrap gap-1">
                  {s.log_files.map((f) => (
                    <Badge key={f}>{f}</Badge>
                  ))}
                  {s.uploaded_runbooks.map((f) => (
                    <Badge key={f} tone="amberline">
                      untrusted: {f}
                    </Badge>
                  ))}
                </div>
                {b && (
                  <dl className="grid grid-cols-2 gap-2 border-t border-rule pt-2 text-[11px]" data-testid="sample-bench">
                    <div>
                      <dt className="label text-dim">Benchmark top suspects</dt>
                      <dd className="mt-0.5 text-ink">{b.top.length ? b.top.join(", ") : "none (quiet)"}</dd>
                    </div>
                    <div>
                      <dt className="label text-dim">Top-1 correct</dt>
                      <dd className="mt-0.5">
                        {b.top1 === undefined ? (
                          <span className="text-dim">n/a</span>
                        ) : b.top1 ? (
                          <span className="text-ok">yes</span>
                        ) : (
                          <span className="font-medium text-red-ink">no{b.top3 ? " (in top-3)" : ""}</span>
                        )}
                      </dd>
                    </div>
                  </dl>
                )}
                <Link
                  href={`/dashboard?sample=${encodeURIComponent(s.id)}`}
                  className="mt-auto inline-flex h-8 items-center justify-center gap-1 bg-ink px-3 text-[11px] uppercase tracking-[0.08em] text-paper hover:bg-ink/85"
                  data-testid={`sample-run-${s.id}`}
                >
                  <Play className="h-3 w-3" /> Investigate
                </Link>
              </CardContent>
            </Card>
          );
        })}
      </div>
    </main>
  );
}
