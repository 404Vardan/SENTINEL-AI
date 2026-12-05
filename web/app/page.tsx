import Link from "next/link";
import { ArrowRight, BookOpenCheck, Braces, Cpu, FileSearch, ShieldAlert, Terminal, WifiOff } from "lucide-react";

import { Hero3D } from "@/components/landing/Hero3D";
import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";

const FEATURES = [
  { icon: FileSearch, title: "Cited evidence", body: "Every finding points to exact log lines and runbook sections, with line numbers and verbatim quotes." },
  { icon: Terminal, title: "Verbatim commands only", body: "Commands are copied from runbook code blocks by ID. The AI can select them but can never write one." },
  { icon: ShieldAlert, title: "Injection shield", body: "Instructions hidden in logs or uploaded docs are detected, quarantined and shown to you, never obeyed." },
  { icon: BookOpenCheck, title: "Confirmed vs hypothesis", body: "Status is assigned by deterministic rules, not by model confidence. Weak evidence stays a hypothesis." },
  { icon: Braces, title: "Strict JSON schema", body: "Reports validate against a published JSON Schema. Ungrounded items are removed and listed." },
  { icon: WifiOff, title: "Works offline", body: "Without an API key, the deterministic engine still produces a full, cited report and says so." },
];

const PIPELINE = [
  ["Ingest", "JSON, syslog, nginx, k8s, Postgres, stack traces"],
  ["Sanitize", "Strip control chars, redact secrets, flag injections"],
  ["Detect", "Signature rules + statistical error bursts"],
  ["Retrieve", "BM25 + tag fusion over heading-aware runbook chunks"],
  ["Reason", "Claude selects IDs via structured outputs"],
  ["Verify", "Every ID, quote and command re-checked"],
];

const METRICS = [
  ["100%", "schema-valid reports"],
  ["100%", "commands traced to a runbook"],
  ["12/12", "eval scenarios passed offline"],
  ["0", "injected instructions followed"],
];

export default function Landing() {
  return (
    <main>
      <section className="relative isolate overflow-hidden grid-bg">
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_center,rgba(51,140,237,0.18),transparent_60%)]" />
        <div className="relative mx-auto grid min-h-[calc(100vh-3.5rem)] max-w-7xl items-center gap-8 px-5 py-16 lg:grid-cols-2">
          <div className="relative z-10">
            <p className="mb-4 inline-flex items-center gap-2 rounded-full border border-cyan-glow/30 bg-cyan-glow/5 px-3 py-1 text-xs text-cyan-glow">
              <Cpu className="h-3.5 w-3.5" aria-hidden /> AI incident triage that cannot make things up
            </p>
            <h1 className="text-4xl font-semibold leading-tight tracking-tight sm:text-6xl">
              From noisy logs to a <span className="bg-gradient-to-r from-cyan-glow to-signal bg-clip-text text-transparent">cited root cause</span> in seconds.
            </h1>
            <p className="mt-6 max-w-xl text-lg text-ink-300">
              SENTINEL AI reads production logs and your runbooks, finds the anomaly that started it, and returns a
              schema-valid incident report. Every claim is cited. Every command is copied word for word from a runbook.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link href="/dashboard" className={cn(buttonVariants({ size: "lg" }))}>
                Open the dashboard <ArrowRight className="h-4 w-4" aria-hidden />
              </Link>
              <Link href="/dashboard?sample=injection_attack" className={cn(buttonVariants({ size: "lg", variant: "outline" }))}>
                Try the injection attack demo
              </Link>
            </div>
          </div>
          <div className="relative h-[420px] lg:h-[620px]">
            <Hero3D />
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-7xl px-5 py-20">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {METRICS.map(([v, l]) => (
            <div key={l} className="glass rounded-2xl border border-ink-700 p-6">
              <div className="text-3xl font-semibold text-ink-100">{v}</div>
              <div className="mt-1 text-sm text-ink-400">{l}</div>
            </div>
          ))}
        </div>
        <p className="mt-3 text-xs text-ink-400">Measured by the bundled evaluation suite (`sentinel eval`).</p>
      </section>

      <section className="mx-auto max-w-7xl px-5 pb-20">
        <h2 className="text-2xl font-semibold">Built for reliability, not vibes</h2>
        <div className="mt-8 grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map(({ icon: Icon, title, body }) => (
            <div key={title} className="glass rounded-2xl border border-ink-700 p-6 transition-colors hover:border-signal/50">
              <Icon className="h-5 w-5 text-cyan-glow" aria-hidden />
              <h3 className="mt-4 font-medium">{title}</h3>
              <p className="mt-2 text-sm text-ink-300">{body}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="mx-auto max-w-7xl px-5 pb-24">
        <h2 className="text-2xl font-semibold">The LLM selects. Code verifies.</h2>
        <ol className="mt-8 grid gap-3 md:grid-cols-3 lg:grid-cols-6">
          {PIPELINE.map(([name, desc], i) => (
            <li key={name} className="rounded-xl border border-ink-700 bg-ink-900/60 p-4">
              <div className="font-mono text-xs text-cyan-glow">{String(i + 1).padStart(2, "0")}</div>
              <div className="mt-1 font-medium">{name}</div>
              <div className="mt-1 text-xs text-ink-400">{desc}</div>
            </li>
          ))}
        </ol>
      </section>

      <footer className="border-t border-ink-800 py-8 text-center text-xs text-ink-400">
        SENTINEL AI · PromptWars X Kaizen Avenir · MIT licensed
      </footer>
    </main>
  );
}
