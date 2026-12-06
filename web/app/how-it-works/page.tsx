import type { Metadata } from "next";
import Link from "next/link";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export const metadata: Metadata = { title: "How it works · SENTINEL" };

const STAGES: { n: string; title: string; body: string; guard: string }[] = [
  {
    n: "01",
    title: "Parse",
    body: "Log files are split into events with timestamps, levels and services. Many formats are recognised (JSON lines, logfmt, syslog, klog, envoy, tracebacks folded into one event). Each event gets a stable ID such as L2:41: file 2, line 41.",
    guard: "Size and line limits, UTF-8 with replacement, no archive extraction.",
  },
  {
    n: "02",
    title: "Sanitise and redact",
    body: "Control and zero-width characters are stripped, secrets (keys, tokens, passwords) are redacted, and text that tries to give instructions (\"ignore previous instructions\", role tags, \"run this command\") is flagged.",
    guard: "Flagged text is quarantined: it can be shown as evidence but never used as a remediation source.",
  },
  {
    n: "03",
    title: "Learn templates and baselines",
    body: "Messages are grouped into templates (Drain) per service and level. For every template the engine learns how often it normally appears, minute by minute.",
    guard: "Deterministic: the same input always produces the same templates.",
  },
  {
    n: "04",
    title: "Detect behaviour changes",
    body: "A template is flagged when it is novel, when its rate is improbably high under a Poisson tail test, or when a steady template stops. Since v0.3 the expected rate is scaled by the service's own traffic, so errors growing in proportion to a healthy spike are not an incident.",
    guard: "When nothing is flagged the report says so (SEV4, no incident) instead of guessing a cause.",
  },
  {
    n: "05",
    title: "Reconstruct and rank",
    body: "Flagged templates are grouped into one incident window, service dependencies are inferred from the logs, and services are ranked by onset order, dependency direction and anomaly strength.",
    guard: "The ranking is labelled as temporal correlation and inferred dependencies, not proven causation.",
  },
  {
    n: "06",
    title: "Retrieve runbooks",
    body: "Runbooks are split by heading into sections with line ranges. BM25 plus category tags pick the relevant sections. Every code block is catalogued as a command with an ID.",
    guard: "Uploaded runbooks are untrusted; their commands always require approval.",
  },
  {
    n: "07",
    title: "Reason (optional)",
    body: "With an API key, Claude reads the evidence and may select findings and commands, but only by ID. It cannot write a command, a citation or a new fact. Without a key, or on any failure, the deterministic path produces the report.",
    guard: "Prompt data sits in randomised delimiters; the output schema accepts IDs only.",
  },
  {
    n: "08",
    title: "Validate and assemble",
    body: "Every ID is checked against what the code produced, every quote must be an exact substring of its source, and claims without log evidence are downgraded to hypotheses. The result is strict JSON with a remediation checklist and line-level citations.",
    guard: "Anything ungrounded is removed and counted in the report's validation section.",
  },
];

const STATUS = [
  { s: "Confirmed", d: "A signature matched its required log evidence and the symptoms of a bundled (trusted) runbook. A model finding can never be confirmed." },
  { s: "Probable", d: "At least two log events support it, or (for a ranked suspect) it scores clearly ahead of the next one." },
  { s: "Hypothesis", d: "Anything weaker. Shown, but never presented as fact." },
];

export default function HowItWorksPage() {
  return (
    <main className="mx-auto max-w-[1100px] space-y-5 px-4 py-6 sm:px-5">
      <header>
        <h1 className="font-display text-3xl leading-tight text-ink">How it works</h1>
        <p className="mt-1 max-w-3xl text-sm text-dim">
          The design rule is <span className="text-ink">the model selects, the code verifies</span>. Code produces every fact a report can refer to; the optional
          language model can only point at those facts by ID. That is why the engine works fully offline and why a report cannot contain an invented command.
        </p>
      </header>

      <ol className="grid gap-3 md:grid-cols-2" data-testid="pipeline">
        {STAGES.map((s) => (
          <li key={s.n}>
            <Card className="h-full">
              <CardHeader>
                <CardTitle code={s.n}>{s.title}</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                <p className="text-sm text-ink">{s.body}</p>
                <p className="border-l-2 border-red-ink pl-2 text-xs text-dim">{s.guard}</p>
              </CardContent>
            </Card>
          </li>
        ))}
      </ol>

      <Card>
        <CardHeader>
          <CardTitle code="09">How sure is a finding?</CardTitle>
        </CardHeader>
        <CardContent>
          <dl className="grid gap-3 sm:grid-cols-3">
            {STATUS.map((x) => (
              <div key={x.s} className="border border-rule bg-paper p-3">
                <dt className="label text-ink">{x.s}</dt>
                <dd className="mt-1 text-xs text-dim">{x.d}</dd>
              </div>
            ))}
          </dl>
          <p className="mt-3 text-xs text-dim">Status is assigned by fixed rules, never by a model&apos;s self-reported confidence.</p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle code="10">Incident memory</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm text-ink">
          <p>
            Each incident is fingerprinted by its warning and error templates. New incidents are compared with past ones in the same session:
            0.70 × TF-IDF cosine of templates + 0.15 × overlap of affected services + 0.15 × same cause category.
          </p>
          <p className="text-xs text-dim">
            A past resolution is shown only after an engineer confirms or corrects that incident. Memory finds recurrences of the same failure; it does not yet
            find the same kind of failure worded differently.
          </p>
        </CardContent>
      </Card>

      <p className="text-sm text-dim">
        Try it in the <Link href="/dashboard" className="text-ink underline">console</Link>, browse the <Link href="/runbooks" className="text-ink underline">runbooks</Link>, or see the
        measured <Link href="/evaluation" className="text-ink underline">evaluation</Link>.
      </p>
    </main>
  );
}
