"use client";

import { FileText, ScrollText, ShieldAlert, X } from "lucide-react";
import { useEffect } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { EvidenceRef, Sources } from "@/lib/types";

interface Props {
  evidence: EvidenceRef | null;
  sources: Sources | null;
  onClose: () => void;
}

function Highlighted({ text, quote }: { text: string; quote: string }) {
  const i = quote ? text.indexOf(quote) : -1;
  if (i < 0) return <>{text}</>;
  return (
    <>
      {text.slice(0, i)}
      <mark className="bg-amber px-0.5 text-ink">{text.slice(i, i + quote.length)}</mark>
      {text.slice(i + quote.length)}
    </>
  );
}

export function EvidenceDrawer({ evidence, sources, onClose }: Props) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  if (!evidence) return null;
  const log = evidence.kind === "log" ? sources?.logs[evidence.id] : undefined;
  const chunk = evidence.kind === "doc" ? sources?.chunks[evidence.id] : undefined;
  const [, file, line] = evidence.kind === "log" ? evidence.id.split(":") : [];
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-ink/40" onClick={onClose} role="dialog" aria-modal aria-label="Evidence">
      <aside
        className="h-full w-full max-w-2xl overflow-y-auto border-l-2 border-ink bg-sheet p-6"
        onClick={(e) => e.stopPropagation()}
        data-testid="evidence-drawer"
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <div className="label flex items-center gap-2 text-dim">
              {evidence.kind === "log" ? <ScrollText className="h-4 w-4" aria-hidden /> : <FileText className="h-4 w-4" aria-hidden />}
              {evidence.kind === "log" ? "Log evidence" : "Runbook citation"}
            </div>
            <h3 className="mt-1 break-all text-sm font-medium text-ink">{evidence.id}</h3>
          </div>
          <Button variant="ghost" size="icon" onClick={onClose} aria-label="Close">
            <X className="h-4 w-4" />
          </Button>
        </div>
        {log && (
          <div className="mt-4 space-y-3">
            <div className="flex flex-wrap gap-2">
              <Badge>file: {file}</Badge>
              <Badge>line {line}</Badge>
              <Badge>{log.service}</Badge>
              <Badge tone={log.level === "ERROR" || log.level === "CRITICAL" ? "red" : log.level === "WARN" ? "amber" : "neutral"}>
                {log.level}
              </Badge>
              {log.flagged && (
                <Badge tone="redline">
                  <ShieldAlert className="h-3 w-3" aria-hidden /> possible prompt injection
                </Badge>
              )}
            </div>
            <pre className="whitespace-pre-wrap break-all border border-rule bg-paper p-4 font-mono text-xs leading-relaxed text-ink">
              <Highlighted text={log.text} quote={evidence.quote} />
            </pre>
          </div>
        )}
        {chunk && (
          <div className="mt-4 space-y-3">
            <div className="flex flex-wrap gap-2">
              <Badge>{chunk.doc}</Badge>
              <Badge>
                lines {chunk.line_start}–{chunk.line_end}
              </Badge>
              <Badge tone={chunk.trust === "bundled" ? "ok" : "redline"}>{chunk.trust === "bundled" ? "trusted runbook" : "uploaded (untrusted)"}</Badge>
            </div>
            <p className="text-sm text-ink">{chunk.section_path}</p>
            <pre className="whitespace-pre-wrap break-words border border-rule bg-paper p-4 font-mono text-xs leading-relaxed text-ink">
              <Highlighted text={chunk.text} quote={evidence.quote} />
            </pre>
          </div>
        )}
        {!log && !chunk && (
          <pre className="mt-4 whitespace-pre-wrap break-all border border-rule bg-paper p-4 font-mono text-xs text-ink">
            {evidence.quote}
          </pre>
        )}
      </aside>
    </div>
  );
}
