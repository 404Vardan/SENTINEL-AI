"use client";

import { Bar, BarChart, CartesianGrid, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import type { Sources } from "@/lib/types";

const SERIES = "#338ced"; // categorical slot 1 (dark step), validated against the dark surface

interface Props {
  data: Sources["timeline"];
  start: string | null;
  end: string | null;
}

export function Timeline({ data, start, end }: Props) {
  if (!data.length) return <p className="text-sm text-ink-400">No timestamped events.</p>;
  const rows = data.map((d) => ({ ...d, label: d.minute.slice(11, 16) }));
  const s = start?.slice(11, 16);
  const e = end?.slice(11, 16);
  return (
    <div>
      <div className="h-48 w-full" role="img" aria-label="Error and critical log events per minute">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={rows} margin={{ top: 8, right: 8, left: -18, bottom: 0 }} barCategoryGap={2}>
            <CartesianGrid vertical={false} stroke="#1d2638" />
            <XAxis dataKey="label" tick={{ fill: "#7a879f", fontSize: 11 }} tickLine={false} axisLine={{ stroke: "#2a3550" }} minTickGap={24} />
            <YAxis allowDecimals={false} tick={{ fill: "#7a879f", fontSize: 11 }} tickLine={false} axisLine={false} />
            {s && e && <ReferenceArea x1={s} x2={e} fill="#ff5c5c" fillOpacity={0.06} stroke="#ff5c5c" strokeOpacity={0.25} />}
            <Tooltip
              cursor={{ fill: "rgba(122,135,159,0.12)" }}
              contentStyle={{ background: "#0e1320", border: "1px solid #2a3550", borderRadius: 8, color: "#e6ebf4", fontSize: 12 }}
              labelStyle={{ color: "#a3aec2" }}
              formatter={(v, name) => [v, name === "error" ? "Errors" : String(name)]}
              labelFormatter={(l, p) => {
                const row = p?.[0]?.payload as { total?: number; warn?: number } | undefined;
                return `${l} UTC · ${row?.total ?? 0} events, ${row?.warn ?? 0} warnings`;
              }}
            />
            <Bar dataKey="error" fill={SERIES} radius={[4, 4, 0, 0]} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </div>
      <details className="mt-2 text-xs text-ink-400">
        <summary className="cursor-pointer select-none">View as table</summary>
        <div className="mt-2 max-h-48 overflow-auto">
          <table className="w-full text-left font-mono">
            <thead>
              <tr className="text-ink-300">
                <th className="py-1 pr-4">Minute (UTC)</th>
                <th className="pr-4">Errors</th>
                <th className="pr-4">Warnings</th>
                <th>Total</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.minute} className="border-t border-ink-800">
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
