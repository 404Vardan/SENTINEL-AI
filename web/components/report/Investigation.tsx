"use client";

import { Fragment } from "react";

import { Badge } from "@/components/ui/badge";
import type { AnomalyCluster, EvidenceRef, Investigation, ServiceComparison, Suspect } from "@/lib/types";
import { cn, fmtTime } from "@/lib/utils";

import { StatusBadge } from "./badges";

type Open = (e: EvidenceRef) => void;

const REASON = {
  novel: { label: "new template", cls: "bg-red", text: "text-red-ink" },
  rate: { label: "rate change", cls: "bg-amber", text: "text-amber-ink" },
  stopped: { label: "stopped", cls: "bg-ink", text: "text-ink" },
} as const;

const ms = (t: string | null | undefined) => (t ? Date.parse(t) : NaN);
const pct = (x: number) => `${Math.round(x * 100)}%`;

/** The caveat travels with every view of the ranking: it is correlation, not proof. */
export function Caveat({ inv }: { inv: Investigation }) {
  return (
    <p className="border-l-2 border-amber pl-3 text-xs text-ink" data-testid="causal-caveat">
      <span className="label text-amber-ink">Caveat</span> {inv.caveat}
    </p>
  );
}

export function Suspects({ inv, onOpen }: { inv: Investigation; onOpen: Open }) {
  if (!inv.suspects.length)
    return <p className="text-sm text-dim">No abnormal behaviour strong enough to rank a suspect.</p>;
  return (
    <ol className="space-y-3" data-testid="suspects">
      {inv.suspects.map((s) => (
        <li
          key={s.service}
          className={cn("border bg-paper p-3", s.rank === 1 ? "border-2 border-red-ink" : "border-rule")}
          data-testid={`suspect-${s.rank}`}
        >
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-display text-2xl leading-none text-ink">#{s.rank}</span>
            <span className="text-sm font-medium text-ink">{s.service}</span>
            <StatusBadge status={s.status} />
            {s.category && <Badge tone="outline">{s.category}</Badge>}
            <span className="ml-auto text-[11px] text-dim">
              score {s.score.toFixed(2)} · onset {fmtTime(s.onset)}
            </span>
          </div>
          <ul className="mt-2 list-disc space-y-0.5 pl-4 text-xs text-ink">
            {s.reasons.map((r, i) => (
              <li key={i} className="break-words">
                {r}
              </li>
            ))}
          </ul>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {s.evidence.slice(0, 4).map((e) => (
              <button
                key={e.id}
                onClick={() => onOpen(e)}
                className="border border-rule px-1.5 py-0.5 text-[11px] text-dim hover:border-ink hover:text-ink"
              >
                {e.id}
              </button>
            ))}
          </div>
        </li>
      ))}
    </ol>
  );
}

/** Swim-lane view: one row per anomaly cluster, the bar spans its first → last flagged minute. */
export function AnomalyTimeline({ inv, onOpen }: { inv: Investigation; onOpen: Open }) {
  const rows = [...inv.clusters].filter((c) => c.first_flagged).sort((a, b) => ms(a.first_flagged) - ms(b.first_flagged));
  if (!rows.length) return <p className="text-sm text-dim">No anomaly clusters.</p>;
  const first = Math.min(...rows.map((c) => ms(c.first_flagged)));
  const t1 = Math.max(...rows.map((c) => ms(c.last_flagged ?? c.first_flagged)), first + 60_000);
  // lead-in before the first anomaly so the onset line and the healthy period before it are visible
  const t0 = first - Math.max(120_000, (t1 - first) * 0.15);
  const span = t1 - t0;
  const x = (t: number) => ((t - t0) / span) * 100;
  const onset = ms(inv.onset);
  return (
    <div data-testid="anomaly-timeline">
      <div className="mb-2 flex flex-wrap items-center gap-3 text-[11px] text-dim">
        {(Object.keys(REASON) as (keyof typeof REASON)[]).map((k) => (
          <span key={k} className="flex items-center gap-1.5">
            <span className={cn("inline-block h-2.5 w-4", REASON[k].cls)} aria-hidden /> {REASON[k].label}
          </span>
        ))}
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-3 w-0 border-l-2 border-dashed border-ink" aria-hidden /> incident onset
        </span>
        <span className="ml-auto">
          {fmtTime(new Date(t0).toISOString())} → {fmtTime(new Date(t1).toISOString())}
        </span>
      </div>
      <div className="space-y-1">
        {rows.map((c) => (
          <Lane key={c.id} c={c} x={x} onset={Number.isNaN(onset) ? null : x(onset)} onOpen={onOpen} />
        ))}
      </div>
      <details className="mt-3 text-xs text-dim">
        <summary className="label cursor-pointer select-none">View as table</summary>
        <table className="mt-2 w-full text-left font-mono">
          <thead>
            <tr className="text-ink">
              <th className="py-1 pr-3">Cluster</th>
              <th className="pr-3">Service</th>
              <th className="pr-3">Reason</th>
              <th className="pr-3">First flagged</th>
              <th className="pr-3">Baseline → incident /min</th>
              <th>Template</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((c) => (
              <tr key={c.id} className="border-t border-rule align-top">
                <td className="py-0.5 pr-3">{c.id}</td>
                <td className="pr-3">{c.service}</td>
                <td className="pr-3">{c.reason}</td>
                <td className="pr-3">{fmtTime(c.first_flagged)}</td>
                <td className="pr-3">
                  {c.baseline_per_min} → {c.incident_per_min}
                </td>
                <td className="break-all">{c.template}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  );
}

function Lane({ c, x, onset, onOpen }: { c: AnomalyCluster; x: (t: number) => number; onset: number | null; onOpen: Open }) {
  const a = x(ms(c.first_flagged));
  const b = x(ms(c.last_flagged ?? c.first_flagged));
  const r = REASON[c.reason];
  return (
    <div className="grid grid-cols-[minmax(0,11rem)_1fr] items-center gap-3 sm:grid-cols-[minmax(0,14rem)_1fr]">
      <div className="min-w-0 text-[11px] leading-tight">
        <div className="truncate text-ink">
          {c.id} · {c.service}
        </div>
        <div className={cn("truncate", r.text)}>{r.label}</div>
      </div>
      <div className="relative h-7 border-b border-rule">
        {onset !== null && <span className="absolute inset-y-0 border-l-2 border-dashed border-ink/60" style={{ left: `${onset}%` }} aria-hidden />}
        <button
          type="button"
          onClick={() => c.first_event_id && onOpen({ kind: "log", id: c.first_event_id, quote: "" })}
          title={`${c.explanation}\n${c.template}`}
          aria-label={`${c.id} ${c.service}: ${c.explanation}`}
          className={cn("absolute top-1.5 h-4 min-w-[6px] rounded-r-[4px] ring-2 ring-sheet hover:outline hover:outline-1 hover:outline-ink", r.cls, !c.in_incident && "opacity-50")}
          style={{ left: `${a}%`, width: `${Math.max(b - a, 0.8)}%` }}
        />
      </div>
    </div>
  );
}

/** Layered dependency graph: callers on the left, the services they depend on to the right. */
export function DependencyGraph({ inv }: { inv: Investigation }) {
  const names = inv.services.map((s) => s.service);
  if (!names.length) return <p className="text-sm text-dim">No services.</p>;
  const out = new Map<string, string[]>(names.map((n) => [n, []]));
  inv.edges.forEach((e) => out.get(e.source)?.push(e.target));
  // depth = longest path to a sink (memoised, cycle-safe)
  const depth = new Map<string, number>();
  const visit = (n: string, stack: Set<string>): number => {
    if (depth.has(n)) return depth.get(n)!;
    if (stack.has(n)) return 0;
    stack.add(n);
    const d = Math.max(0, ...(out.get(n) ?? []).map((m) => visit(m, stack) + 1));
    stack.delete(n);
    depth.set(n, d);
    return d;
  };
  names.forEach((n) => visit(n, new Set()));
  const maxD = Math.max(...depth.values());
  const cols: string[][] = Array.from({ length: maxD + 1 }, () => []);
  names.forEach((n) => cols[maxD - depth.get(n)!].push(n));
  cols.forEach((c) => c.sort());
  const W = 170, H = 40, GX = 70, GY = 18, PAD = 8;
  const rowsMax = Math.max(...cols.map((c) => c.length));
  const width = cols.length * W + (cols.length - 1) * GX + PAD * 2;
  const height = rowsMax * H + (rowsMax - 1) * GY + PAD * 2;
  const pos = new Map<string, { x: number; y: number }>();
  cols.forEach((c, i) => {
    const off = ((rowsMax - c.length) * (H + GY)) / 2;
    c.forEach((n, j) => pos.set(n, { x: PAD + i * (W + GX), y: PAD + off + j * (H + GY) }));
  });
  const rank = new Map(inv.suspects.map((s) => [s.service, s.rank]));
  const svc = new Map(inv.services.map((s) => [s.service, s]));
  return (
    <div data-testid="dependency-graph">
      <svg viewBox={`0 0 ${width} ${height}`} className="h-auto w-full max-w-full" role="img" aria-label="Inferred service dependency graph with ranked suspects">
        <defs>
          <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0,0 L10,5 L0,10 z" fill="#111110" />
          </marker>
        </defs>
        {inv.edges.map((e) => {
          const a = pos.get(e.source), b = pos.get(e.target);
          if (!a || !b) return null;
          const forward = b.x > a.x;
          const x1 = forward ? a.x + W : a.x + W / 2, y1 = forward ? a.y + H / 2 : a.y + H;
          const x2 = forward ? b.x : b.x + W / 2, y2 = forward ? b.y + H / 2 : b.y;
          const mx = (x1 + x2) / 2;
          return (
            <path key={`${e.source}>${e.target}`} d={forward ? `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}` : `M${x1},${y1} L${x2},${y2}`} fill="none" stroke="#111110" strokeWidth={1.5} markerEnd="url(#arrow)">
              <title>{`${e.source} → ${e.target}: ${e.evidence}`}</title>
            </path>
          );
        })}
        {names.map((n) => {
          const p = pos.get(n)!;
          const r = rank.get(n);
          const s = svc.get(n)!;
          const top = r === 1;
          return (
            <g key={n} data-testid={`node-${n}`} data-rank={r ?? ""}>
              <title>{`${n}${r ? ` · suspect #${r}` : ""}${s.anomalous ? ` · abnormal from ${s.onset ?? "?"}` : " · normal"} · ${s.events} events`}</title>
              <rect
                x={p.x} y={p.y} width={W} height={H}
                fill={top ? "#ff3b1f" : "#f1ede3"}
                stroke={r ? "#b3200a" : s.anomalous ? "#111110" : "#c9c2b2"}
                strokeWidth={r ? 2.5 : 1.5}
                strokeDasharray={r && !top ? "5 3" : undefined}
              />
              <text x={p.x + 10} y={p.y + 17} fontSize={12} fill="#111110" fontFamily="IBM Plex Mono, monospace">
                {n.length > 19 ? `${n.slice(0, 18)}…` : n}
              </text>
              <text x={p.x + 10} y={p.y + 32} fontSize={10} fill={top ? "#111110" : "#5e584d"} fontFamily="IBM Plex Mono, monospace">
                {r ? `suspect #${r}` : s.anomalous ? "abnormal" : "normal"}
              </text>
            </g>
          );
        })}
      </svg>
      <div className="mt-2 flex flex-wrap gap-3 text-[11px] text-dim">
        <span className="flex items-center gap-1.5"><span className="inline-block h-3 w-4 border-2 border-red-ink bg-red" aria-hidden /> top suspect</span>
        <span className="flex items-center gap-1.5"><span className="inline-block h-3 w-4 border-2 border-dashed border-red-ink" aria-hidden /> other suspects</span>
        <span className="flex items-center gap-1.5"><span className="inline-block h-3 w-4 border border-ink" aria-hidden /> abnormal</span>
        <span className="flex items-center gap-1.5"><span className="inline-block h-3 w-4 border border-rule" aria-hidden /> normal</span>
        <span>arrow = depends on (inferred from logs)</span>
      </div>
      <details className="mt-2 text-xs text-dim">
        <summary className="label cursor-pointer select-none">How each dependency was inferred ({inv.edges.length})</summary>
        <ul className="mt-2 space-y-1">
          {inv.edges.map((e) => (
            <li key={`${e.source}>${e.target}`} className="break-words">
              <span className="text-ink">{e.source} → {e.target}</span> · {e.evidence}
              {e.example_event_id ? ` · ${e.example_event_id}` : ""}
            </li>
          ))}
          {!inv.edges.length && <li>No dependency could be inferred from these logs.</li>}
        </ul>
      </details>
    </div>
  );
}

/** Healthy baseline vs incident window, per abnormal service. */
export function Comparison({ rows }: { rows: ServiceComparison[] }) {
  if (!rows.length) return <p className="text-sm text-dim">No abnormal services to compare.</p>;
  return (
    <div className="overflow-x-auto" data-testid="comparison">
      <table className="w-full min-w-[560px] text-left text-xs">
        <thead>
          <tr className="label text-dim">
            <th className="py-1.5 pr-3 font-normal">Service</th>
            <th className="pr-3 font-normal">Events / min</th>
            <th className="pr-3 font-normal">Error ratio</th>
            <th className="pr-3 font-normal">New</th>
            <th className="pr-3 font-normal">Rate Δ</th>
            <th className="font-normal">Stopped</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const worse = r.incident_error_ratio - r.baseline_error_ratio >= 0.1;
            return (
              <Fragment key={r.service}>
                <tr className="border-t border-rule">
                  <td className="py-1.5 pr-3 text-ink">{r.service}</td>
                  <td className="pr-3 text-ink">
                    {r.baseline_events_per_min} <span className="text-dim">→</span> {r.incident_events_per_min}
                  </td>
                  <td className={cn("pr-3", worse ? "text-red-ink" : "text-ink")}>
                    {pct(r.baseline_error_ratio)} <span className="text-dim">→</span> {pct(r.incident_error_ratio)}
                  </td>
                  <td className="pr-3 text-ink">{r.new_templates}</td>
                  <td className="pr-3 text-ink">{r.rate_changes}</td>
                  <td className="text-ink">{r.stopped_templates}</td>
                </tr>
              </Fragment>
            );
          })}
        </tbody>
      </table>
      <p className="mt-2 text-[11px] text-dim">Healthy = the learned baseline before onset; incident = from onset to the last flagged event.</p>
    </div>
  );
}

export function topSuspect(inv: Investigation | null | undefined): Suspect | undefined {
  return inv?.suspects[0];
}
