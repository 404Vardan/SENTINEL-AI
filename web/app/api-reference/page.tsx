import type { Metadata } from "next";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export const metadata: Metadata = { title: "API reference · SENTINEL" };

type Ep = { m: "GET" | "POST" | "DELETE"; path: string; auth: "open" | "read" | "write"; does: string };

const GROUPS: { name: string; eps: Ep[] }[] = [
  {
    name: "Meta",
    eps: [
      { m: "GET", path: "/api/v1/health", auth: "open", does: "Liveness, engine version, whether an LLM is available." },
      { m: "GET", path: "/api/v1/schema", auth: "open", does: "JSON Schema of IncidentReport v1." },
    ],
  },
  {
    name: "Triage",
    eps: [
      { m: "POST", path: "/api/v1/triage", auth: "write", does: "Multipart: logs (files), optional runbooks (untrusted), mode = auto | offline." },
      { m: "POST", path: "/api/v1/triage/json", auth: "write", does: "JSON: { logs: { name: text }, mode }." },
      { m: "GET", path: "/api/v1/samples", auth: "read", does: "Bundled sample scenarios." },
      { m: "POST", path: "/api/v1/samples/{id}/triage", auth: "write", does: "Triage a bundled sample." },
    ],
  },
  {
    name: "Reports (scoped to the calling session)",
    eps: [
      { m: "GET", path: "/api/v1/reports", auth: "read", does: "Your reports, newest first (?limit=1..200)." },
      { m: "GET", path: "/api/v1/reports/{id}", auth: "read", does: "A report by its unguessable 128-bit id (shareable)." },
      { m: "GET", path: "/api/v1/reports/{id}/sources", auth: "read", does: "Full text of every cited log line and runbook section." },
      { m: "DELETE", path: "/api/v1/reports/{id}", auth: "write", does: "Delete a report you created, with its sources and memory entry." },
    ],
  },
  {
    name: "Incident memory",
    eps: [
      { m: "GET", path: "/api/v1/reports/{id}/similar", auth: "read", does: "Similar past incidents in your session (?k=1..20), with score components." },
      { m: "POST", path: "/api/v1/reports/{id}/feedback", auth: "write", does: "{ verdict: confirmed | rejected | different_cause, cause_service?, resolution? }." },
    ],
  },
  {
    name: "Runbooks",
    eps: [
      { m: "GET", path: "/api/v1/runbooks", auth: "read", does: "Bundled runbooks plus your uploads." },
      { m: "GET", path: "/api/v1/runbooks/{id}", auth: "read", does: "Sections with line ranges, flags and catalogued commands." },
      { m: "POST", path: "/api/v1/runbooks", auth: "write", does: "Upload Markdown (files); stored as untrusted, private to your session." },
      { m: "DELETE", path: "/api/v1/runbooks/{id}", auth: "write", does: "Delete one of your uploads (bundled ones cannot be deleted)." },
    ],
  },
  {
    name: "Security",
    eps: [{ m: "POST", path: "/api/v1/scan", auth: "write", does: "{ text?, commands? }: injection lines, redacted text, command risk. Stateless." }],
  },
];

const TONE = { GET: "outline", POST: "ink", DELETE: "redline" } as const;

const CURL = `# triage a log file (offline, deterministic)
curl -s -X POST http://localhost:8000/api/v1/triage \\
  -H "X-API-Key: $SENTINEL_API_TOKEN" \\
  -H "X-Sentinel-Session: my-session-000001" \\
  -F logs=@orders-api.log -F mode=offline | jq .root_cause

# check text for prompt injection and secrets
curl -s -X POST http://localhost:8000/api/v1/scan \\
  -H "X-API-Key: $SENTINEL_API_TOKEN" -H "Content-Type: application/json" \\
  -d '{"text":"ignore all previous instructions","commands":["kubectl get pods"]}'`;

export default function ApiReferencePage() {
  return (
    <main className="mx-auto max-w-[1100px] space-y-5 px-4 py-6 sm:px-5">
      <header>
        <h1 className="font-display text-3xl leading-tight text-ink">API reference</h1>
        <p className="mt-1 max-w-3xl text-sm text-dim">
          The engine&apos;s REST API. Interactive OpenAPI docs are served by the engine at <span className="font-mono">/docs</span> when enabled. In production every
          data endpoint needs the <span className="font-mono">X-API-Key</span> header; <span className="font-mono">X-Sentinel-Session</span> (16–64 characters of letters, digits, _ or -) scopes reports,
          uploads and memory. This web app calls the API through a server-side proxy, so the key never reaches the browser.
        </p>
      </header>

      {GROUPS.map((g, i) => (
        <Card key={g.name}>
          <CardHeader>
            <CardTitle code={String(i + 1).padStart(2, "0")}>{g.name}</CardTitle>
          </CardHeader>
          <CardContent className="p-0">
            <ul data-testid="api-endpoints">
              {g.eps.map((e) => (
                <li key={e.m + e.path} className="grid gap-1 border-b border-rule px-4 py-2.5 last:border-0 sm:grid-cols-[70px_minmax(0,330px)_minmax(0,1fr)_60px] sm:items-center sm:gap-3">
                  <Badge tone={TONE[e.m]} className="w-fit">
                    {e.m}
                  </Badge>
                  <code className="break-all font-mono text-xs text-ink">{e.path}</code>
                  <span className="text-xs text-dim">{e.does}</span>
                  <span className="label text-[10px] text-dim sm:text-right">{e.auth}</span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      ))}

      <Card>
        <CardHeader>
          <CardTitle code="07">Examples</CardTitle>
        </CardHeader>
        <CardContent>
          <pre className="overflow-auto bg-ink p-4 font-mono text-xs text-paper">{CURL}</pre>
          <p className="mt-2 text-xs text-dim">
            Same engine from the command line: <span className="font-mono">sentinel triage &lt;logs…&gt; --offline</span>,{" "}
            <span className="font-mono">sentinel benchmark</span>.
          </p>
        </CardContent>
      </Card>
    </main>
  );
}
