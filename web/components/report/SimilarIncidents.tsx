"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import type { SimilarResponse, Verdict } from "@/lib/types";
import { fmtTime } from "@/lib/utils";

const VERDICT_LABEL: Record<Verdict, string> = {
  confirmed: "Confirmed by engineer",
  rejected: "Rejected by engineer",
  different_cause: "Corrected by engineer",
};

export function SimilarIncidents({ reportId, services }: { reportId: string; services: string[] }) {
  const [data, setData] = useState<SimilarResponse | null>(null);
  const [missing, setMissing] = useState(false);
  const [verdict, setVerdict] = useState<Verdict | null>(null);
  const [cause, setCause] = useState("");
  const [resolution, setResolution] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    api
      .similar(reportId)
      .then((d) => {
        setData(d);
        setMissing(false);
      })
      .catch(() => setMissing(true));
  }, [reportId]);
  useEffect(load, [load]);

  if (missing)
    return (
      <p className="text-sm text-dim" data-testid="similar-missing">
        Not in this session&apos;s incident memory (healthy runs are not remembered; shared links show only the viewer&apos;s own history).
      </p>
    );
  if (!data) return <p className="text-sm text-dim">Loading incident memory…</p>;

  const fb = data.feedback.feedback;
  const submit = async () => {
    if (!verdict) return;
    setBusy(true);
    setError(null);
    try {
      await api.feedback(reportId, {
        verdict,
        ...(verdict === "different_cause" ? { cause_service: cause.trim() } : {}),
        ...(verdict !== "rejected" && resolution.trim() ? { resolution: resolution.trim() } : {}),
      });
      setVerdict(null);
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4" data-testid="similar-incidents">
      <section className="border border-rule bg-paper p-3" data-testid="feedback">
        <div className="label text-dim">Your verdict on this ranking</div>
        <p className="mt-1 text-xs text-ink">
          Ranked cause: <span className="font-medium">{data.ranked_cause.service ?? "none"}</span>
          {data.ranked_cause.category ? ` · ${data.ranked_cause.category}` : ""}. Nothing counts as correct until an engineer confirms it.
        </p>
        {fb ? (
          <div className="mt-2 flex flex-wrap items-center gap-2 text-xs" data-testid="feedback-state">
            <Badge tone={fb === "confirmed" ? "ok" : fb === "rejected" ? "redline" : "amberline"}>{VERDICT_LABEL[fb]}</Badge>
            {data.feedback.feedback_cause_service && <span>actual cause: {data.feedback.feedback_cause_service}</span>}
            {data.feedback.resolution && <span className="text-dim">resolution recorded</span>}
          </div>
        ) : (
          <div className="mt-2 text-xs text-dim" data-testid="feedback-state">
            Unverified
          </div>
        )}
        <div className="mt-3 flex flex-wrap gap-2" role="group" aria-label="Verdict">
          {(["confirmed", "rejected", "different_cause"] as Verdict[]).map((v) => (
            <Button key={v} size="sm" variant={verdict === v ? "default" : "outline"} onClick={() => setVerdict(v)} data-testid={`verdict-${v}`} aria-pressed={verdict === v}>
              {v === "confirmed" ? "Confirm" : v === "rejected" ? "Reject" : "Different cause"}
            </Button>
          ))}
        </div>
        {verdict && (
          <div className="mt-3 space-y-2">
            {verdict === "different_cause" && (
              <label className="block text-xs text-ink">
                Actual cause service
                <input
                  list="svc-options"
                  value={cause}
                  onChange={(e) => setCause(e.target.value)}
                  maxLength={128}
                  className="mt-1 block w-full border border-ink/70 bg-sheet px-2 py-1 font-mono text-xs"
                  data-testid="feedback-cause"
                />
                <datalist id="svc-options">
                  {services.map((s) => (
                    <option key={s} value={s} />
                  ))}
                </datalist>
              </label>
            )}
            {verdict !== "rejected" && (
              <label className="block text-xs text-ink">
                Resolution (optional, secrets are redacted)
                <textarea
                  value={resolution}
                  onChange={(e) => setResolution(e.target.value)}
                  maxLength={2000}
                  rows={2}
                  className="mt-1 block w-full border border-ink/70 bg-sheet px-2 py-1 font-mono text-xs"
                  data-testid="feedback-resolution"
                />
              </label>
            )}
            <Button size="sm" onClick={submit} disabled={busy || (verdict === "different_cause" && !cause.trim())} data-testid="feedback-submit">
              Record verdict
            </Button>
            {error && <p className="text-xs text-red-ink">{error}</p>}
          </div>
        )}
      </section>

      <section>
        <div className="label text-dim">Similar past incidents in this session</div>
        {data.items.length === 0 ? (
          <p className="mt-2 text-sm text-dim" data-testid="similar-empty">
            No similar incident yet. Memory fills as you triage more incidents.
          </p>
        ) : (
          <ul className="mt-2 space-y-2">
            {data.items.map((s) => (
              <li key={s.report_id} className="border border-rule bg-paper p-2.5" data-testid="similar-item">
                <div className="flex items-center gap-2">
                  <span className="font-display text-xl leading-none text-ink">{Math.round(s.similarity * 100)}%</span>
                  <Link href={`/reports/${s.report_id}`} className="min-w-0 truncate text-sm text-ink underline-offset-2 hover:underline">
                    {s.title}
                  </Link>
                </div>
                <div className="mt-1 text-[11px] text-dim">
                  {fmtTime(s.created_at)} · templates {Math.round(s.template_similarity * 100)}%
                  {s.shared_services.length ? ` · shares ${s.shared_services.join(", ")}` : ""}
                </div>
                <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs">
                  <span className="text-ink">cause: {s.root_cause_service ?? "—"}</span>
                  {s.feedback ? (
                    <Badge tone={s.feedback === "confirmed" ? "ok" : s.feedback === "rejected" ? "redline" : "amberline"}>{VERDICT_LABEL[s.feedback]}</Badge>
                  ) : (
                    <Badge tone="dashed">Unverified</Badge>
                  )}
                </div>
                {s.resolution && (
                  <p className="mt-1.5 border-l-2 border-ok pl-2 text-xs text-ink" data-testid="similar-resolution">
                    {s.resolution}
                  </p>
                )}
              </li>
            ))}
          </ul>
        )}
        <p className="mt-2 text-[11px] text-dim">{data.method}</p>
      </section>
    </div>
  );
}
