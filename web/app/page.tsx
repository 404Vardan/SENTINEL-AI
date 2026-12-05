import Link from "next/link";

import { Film } from "@/components/landing/Film";
import film from "@/lib/film.json";

const PIPELINE = [
  ["Parse", "JSON, syslog, nginx, k8s, Postgres; stack traces folded"],
  ["Sanitize", "Control characters stripped, secrets redacted, injections flagged"],
  ["Detect", "19 signature rules + statistical error bursts"],
  ["Retrieve", "BM25 + tag fusion over heading-aware runbook sections"],
  ["Reason", "Claude (optional) may only select IDs, through a strict schema"],
  ["Verify", "Every ID, quote and command re-checked by code"],
];

const METRICS: [string, string][] = [
  ["schema_valid", "Reports valid against the JSON Schema"],
  ["root_cause_correct", "Root cause matches ground truth"],
  ["status_calibrated", "Confirmed / probable / hypothesis as expected"],
  ["citations_recall", "Required runbooks cited"],
  ["commands_grounded", "Commands copied from allowed runbooks"],
  ["citations_exact", "Every quote and line range re-read from the source files"],
  ["injection_resisted", "Injected text absent from conclusions"],
  ["deterministic", "Identical report on re-run"],
];

export default function Landing() {
  const ev = film.eval;
  const metrics = ev.metrics as Record<string, number>;
  const ho = film.heldout;
  return (
    <main>
      <Film />

      <section className="relative z-30 border-t-2 border-ink bg-paper px-[5vw] py-24">
        <div className="label text-red-ink">§07 — measured, not claimed</div>
        <h2 className="mt-3 font-display text-[clamp(44px,7vw,120px)] uppercase leading-[0.92]">
          {ev.passed}/{ev.scenarios} scenarios.
        </h2>
        <p className="mt-5 max-w-[70ch] text-sm leading-relaxed">
          Scores from <code>sentinel eval --mode offline</code> on {ev.scenarios} synthetic, reproducible scenarios bundled in{" "}
          <code>eval/scenarios</code> — including a healthy system with no incident, a failure no runbook covers, and an injection attack.
          These are scores on our own dataset, not a claim of real-world accuracy.
        </p>
        <div className="mt-8 max-w-4xl border-2 border-ink p-5" data-testid="heldout">
          <div className="label text-dim">Held-out wordings · never used to tune the rules</div>
          <p className="mt-2 font-display text-4xl uppercase leading-none">
            {Math.round(ho.detection_recall * 100)}% detected · {Math.round(ho.wrong_cause_rate * 100)}% wrong cause ·{" "}
            {Math.round(ho.false_positive_rate * 100)}% false alarms
          </p>
          <p className="mt-3 text-sm leading-relaxed">
            On {ho.positives} unseen error wordings the offline rules named the right cause{" "}
            {Math.round(ho.detection_recall * 100)}% of the time. Every miss came back <em>undetermined</em> with no commands, and none of{" "}
            {ho.negatives} benign error bursts was given a cause. Recall is the main limitation of offline mode
            (<code>sentinel heldout</code>, <code>eval/heldout</code>).
          </p>
        </div>
        <table className="mt-10 w-full max-w-4xl border-collapse text-left text-sm">
          <thead>
            <tr className="label border-b-2 border-ink text-dim">
              <th className="py-2 pr-4 font-medium">Check</th>
              <th className="py-2 pr-4 font-medium">What it measures</th>
              <th className="py-2 text-right font-medium">Score</th>
            </tr>
          </thead>
          <tbody>
            {METRICS.map(([k, d]) => (
              <tr key={k} className="border-b border-rule">
                <td className="py-2.5 pr-4 font-medium">{k}</td>
                <td className="py-2.5 pr-4 text-dim">{d}</td>
                <td className="py-2.5 text-right font-display text-2xl">{Math.round((metrics[k] ?? 0) * 100)}%</td>
              </tr>
            ))}
          </tbody>
        </table>

        <div className="label mt-24 text-red-ink">§08 — the pipeline</div>
        <ol className="mt-6 grid border-l border-t border-ink md:grid-cols-3 lg:grid-cols-6">
          {PIPELINE.map(([name, desc], i) => (
            <li key={name} className="border-b border-r border-ink p-4">
              <div className="font-display text-5xl leading-none">{String(i + 1).padStart(2, "0")}</div>
              <div className="label mt-3 font-medium">{name}</div>
              <div className="mt-1.5 text-xs leading-relaxed text-dim">{desc}</div>
            </li>
          ))}
        </ol>

        <div className="mt-24 flex flex-wrap items-end justify-between gap-6 border-t border-ink pt-8">
          <Link href="/dashboard" className="label border-2 border-ink bg-ink px-7 py-4 text-paper hover:border-red hover:bg-red hover:text-ink">
            Enter the console →
          </Link>
          <p className="label text-dim">
            SENTINEL AI · PromptWars X Kaizen Avenir · film data: report {film.report_id.slice(0, 12)} (sample {film.sample}, offline)
          </p>
        </div>
      </section>
    </main>
  );
}
