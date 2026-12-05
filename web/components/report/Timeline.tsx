"use client";

import { Bar, BarChart, CartesianGrid, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import type { Sources } from "@/lib/types";

// Single series on the paper surface: error events in red-ink (5.2:1 vs paper). Text stays in ink/dim tokens.
const SERIES = "#b3200a";
const DIM = "#5e584d";
const RULE = "#c9c2b2";

interface Props {
  data: Sources["timeline"];
  start: string | null;
  end: string | null;
}

export function Timeline({ data, start, end }: Props) {
  if (!data.length) return <p className="text-sm text-dim">No timestamped events.</p>;
  const rows = data.map((d) => ({ ...d, label: d.minute.slice(11, 16) }));
  const s = start?.slice(11, 16);
  const e = end?.slice(11, 16);
  return (
    <div>
      <div className="h-48 w-full" role="img" aria-label="Error and critical log events per minute">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={rows} margin={{ top: 8, right: 8, left: -18, bottom: 0 }} barCategoryGap={2}>
            <CartesianGrid vertical={false} stroke={RULE} strokeDasharray="2 4" />
            <XAxis dataKey="label" tick={{ fill: DIM, fontSize: 11 }} tickLine={false} axisLine={{ stroke: "#111110" }} minTickGap={24} />
            <YAxis allowDecimals={false} tick={{ fill: DIM, fontSize: 11 }} tickLine={false} axisLine={false} />
            {s && e && <ReferenceArea x1={s} x2={e} fill="#111110" fillOpacity={0.06} stroke="#111110" strokeOpacity={0.5} strokeDasharray="3 3" />}
            <Tooltip
              cursor={{ fill: "rgba(17,17,16,0.08)" }}
              contentStyle={{ background: "#f1ede3", border: "1px solid #111110", borderRadius: 0, color: "#111110", fontSize: 12, fontFamily: "IBM Plex Mono, monospace" }}
              labelStyle={{ color: DIM }}
              itemStyle={{ color: "#111110" }}
              formatter={(v, name) => [v, name === "error" ? "Errors" : String(name)]}
              labelFormatter={(l, p) => {
                const row = p?.[0]?.payload as { total?: number; warn?: number } | undefined;
                return `${l} UTC · ${row?.total ?? 0} events, ${row?.warn ?? 0} warnings`;
              }}
            />
            <Bar dataKey="error" fill={SERIES} radius={[1, 1, 0, 0]} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </div>
      <details className="mt-2 text-xs text-dim">
        <summary className="label cursor-pointer select-none">View as table</summary>
        <div className="mt-2 max-h-48 overflow-auto">
          <table className="w-full text-left font-mono">
            <thead>
              <tr className="text-ink">
                <th className="py-1 pr-4">Minute (UTC)</th>
                <th className="pr-4">Errors</th>
                <th className="pr-4">Warnings</th>
                <th>Total</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.minute} className="border-t border-rule">
                  <td className="py-0.5 pr-4">{r.label}</td>
                  <td className="pr-4">{r.error}</td>
                  <td className="pr-4">{r.warn}</td>
                  <td>{r.total}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}
