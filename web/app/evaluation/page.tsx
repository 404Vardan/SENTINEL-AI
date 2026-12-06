import type { Metadata } from "next";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import bench from "@/lib/benchmark.json";

export const metadata: Metadata = { title: "Evaluation · SENTINEL" };

type Metrics = Record<string, number>;
type Scenario = {
  id: string;
  incident: boolean;
  detected: boolean;
  top: string[];
  category: string | null;
  status: string;
  top1?: boolean;
  top3?: boolean;
  ttd_s?: number | null;
};
type Run = { metrics: Metrics; scenarios: Scenario[] };

const current = bench.current as unknown as Record<string, Run>;
const before = (bench.set2_before_fix as unknown as Record<string, Run>)["held-out-2 · behavioral"];

const SETS: { key: string; name: string; note: string }[] = [
  { key: "development · behavioral", name: "Development", note: "Used while building the engine. Not evidence of generalisation." },
  { key: "held-out · behavioral", name: "Held-out #1", note: "Frozen. Its healthy-spike failure motivated v0.3, so its false-positive rate is not independent evidence." },
  { key: "held-out-2 · behavioral", name: "Held-out #2", note: "Frozen before the v0.3 fix; fix pre-registered and measured once." },
];

const ROWS: { key: string; label: string; kind: "pct" | "int" }[] = [
  { key: "scenarios", label: "Scenarios", kind: "int" },
  { key: "incidents", label: "Incidents / healthy", kind: "int" },
  { key: "detection_recall", label: "Detection recall", kind: "pct" },
  { key: "false_positive_rate", label: "False-positive rate (healthy runs)", kind: "pct" },
  { key: "root_cause_top1", label: "Root-cause service, top-1", kind: "pct" },
  { key: "root_cause_top3", label: "Root-cause service, top-3", kind: "pct" },
  { key: "category_top1", label: "Failure category, top-1", kind: "pct" },
  { key: "ttd_within_60s", label: "Onset within 60 s", kind: "pct" },
  { key: "confirmed_wrong", label: "Wrong causes marked confirmed", kind: "int" },
];

const pct = (v: number) => `${(v * 100).toFixed(1)}%`;

function cell(m: Metrics, key: string, kind: "pct" | "int") {
  if (key === "incidents") return `${m.incidents} / ${m.healthy}`;
  return kind === "pct" ? pct(m[key]) : String(m[key]);
}

function Mark({ ok }: { ok?: boolean }) {
  if (ok === undefined) return <span className="text-dim">—</span>;
  return ok ? <span className="text-ok">yes</span> : <span className="font-medium text-red-ink">no</span>;
}

export default function EvaluationPage() {
  const after = current["held-out-2 · behavioral"];
  return (
    <main className="mx-auto max-w-[1200px] space-y-5 px-4 py-6 sm:px-5">
      <header>
        <h1 className="font-display text-3xl leading-tight text-ink">Evaluation</h1>
        <p className="mt-1 max-w-3xl text-sm text-dim">
          Measured results of the offline behavioural analyzer, copied from <span className="font-mono">{bench.source_files.current}</span> (a test fails if
          this page and that file disagree). The scenarios are synthetic and written by the same developer as the engine: these are not real-world accuracy
          figures.
        </p>
      </header>

      <Card>
        <CardHeader>
          <CardTitle code="01">Three benchmark sets</CardTitle>
        </CardHeader>
        <CardContent className="overflow-x-auto p-0">
          <table className="w-full text-sm" data-testid="eval-metrics">
            <thead>
              <tr className="border-b border-rule text-left">
                <th className="label px-4 py-2 font-normal text-dim">Metric</th>
                {SETS.map((s) => (
                  <th key={s.key} className="label px-3 py-2 text-right font-normal text-dim">
                    {s.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {ROWS.map((r) => (
                <tr key={r.key} className="border-b border-rule last:border-0">
                  <td className="px-4 py-2 text-ink">{r.label}</td>
                  {SETS.map((s) => (
                    <td key={s.key} className="px-3 py-2 text-right font-mono text-ink" data-testid={`m-${s.name}-${r.key}`}>
                      {cell(current[s.key].metrics, r.key, r.kind)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          <ul className="space-y-1 border-t border-rule px-4 py-3 text-xs text-dim">
            {SETS.map((s) => (
              <li key={s.key}>
                <span className="text-ink">{s.name}:</span> {s.note}
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle code="02">v0.3 traffic normalisation, before and after (held-out #2)</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="grid gap-3 sm:grid-cols-3" data-testid="eval-before-after">
            {[
              { k: "false_positive_rate", l: "False-positive rate" },
              { k: "root_cause_top1", l: "Root cause top-1" },
              { k: "ttd_within_60s", l: "Onset within 60 s" },
            ].map(({ k, l }) => (
              <div key={k} className="border border-rule bg-paper p-3">
                <div className="label text-dim">{l}</div>
                <div className="mt-1 flex items-baseline gap-2 font-mono text-ink">
                  <span className="text-dim line-through">{pct(before.metrics[k])}</span>
                  <span>→</span>
                  <span className="font-display text-3xl leading-none">{pct(after.metrics[k])}</span>
                </div>
              </div>
            ))}
          </div>
          <p className="mt-3 text-xs text-dim">
            Before: v0.2 baseline recorded on held-out #2 before any detector change ({bench.source_files.set2_before_fix}). The rate test now scales a template&apos;s
            expected count by the service&apos;s traffic, so errors that grow in proportion to a healthy spike are not flagged, while errors growing faster than
            traffic still are. Held-out #2 was written knowing the targeted failure mode, so it is a targeted test, not an unbiased sample.
          </p>
        </CardContent>
      </Card>

      {SETS.slice(1).map((s, i) => (
        <Card key={s.key}>
          <CardHeader>
            <CardTitle code={`0${i + 3}`}>{s.name} · per scenario</CardTitle>
            <Badge tone="neutral">known failures recorded, not special-cased</Badge>
          </CardHeader>
          <CardContent className="overflow-x-auto p-0">
            <table className="w-full text-xs" data-testid="eval-scenarios">
              <thead>
                <tr className="border-b border-rule text-left">
                  <th className="label px-4 py-2 font-normal text-dim">Scenario</th>
                  <th className="label px-2 py-2 font-normal text-dim">Incident</th>
                  <th className="label px-2 py-2 font-normal text-dim">Detected</th>
                  <th className="label px-2 py-2 font-normal text-dim">Ranked suspects</th>
                  <th className="label px-2 py-2 font-normal text-dim">Top-1</th>
                  <th className="label px-2 py-2 font-normal text-dim">Top-3</th>
                  <th className="label px-4 py-2 text-right font-normal text-dim">TTD</th>
                </tr>
              </thead>
              <tbody>
                {current[s.key].scenarios.map((sc) => {
                  const fail = sc.incident ? sc.top1 === false : sc.detected;
                  return (
                    <tr key={sc.id} className={`border-b border-rule last:border-0 ${fail ? "bg-paper" : ""}`}>
                      <td className="px-4 py-1.5 font-mono text-ink">{sc.id}</td>
                      <td className="px-2 py-1.5">{sc.incident ? "yes" : "healthy"}</td>
                      <td className="px-2 py-1.5">
                        {sc.incident ? <Mark ok={sc.detected} /> : sc.detected ? <span className="font-medium text-red-ink">false alarm</span> : <span className="text-ok">quiet</span>}
                      </td>
                      <td className="px-2 py-1.5 text-ink">{sc.top.length ? sc.top.join(", ") : "—"}</td>
                      <td className="px-2 py-1.5">
                        <Mark ok={sc.top1} />
                      </td>
                      <td className="px-2 py-1.5">
                        <Mark ok={sc.top3} />
                      </td>
                      <td className="px-4 py-1.5 text-right font-mono text-dim">{sc.ttd_s == null ? "—" : `${sc.ttd_s} s`}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </CardContent>
        </Card>
      ))}

      <p className="text-xs text-dim">
        Reproduce with <span className="font-mono">sentinel benchmark</span> in <span className="font-mono">engine/</span>. Full methodology and every known failure are in
        docs/EVALUATION.md.
      </p>
    </main>
  );
}
