"use client";

import { ShieldAlert, Trash2, Upload } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api";
import type { RunbookDetail, RunbookSummary } from "@/lib/types";
import { cn } from "@/lib/utils";

export function Runbooks() {
  const [list, setList] = useState<RunbookSummary[] | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<RunbookDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  const load = useCallback(() => {
    api
      .runbooks()
      .then((r) => {
        setList(r);
        setSelected((s) => (s && r.some((x) => x.id === s) ? s : (r[0]?.id ?? null)));
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);
  useEffect(load, [load]);

  useEffect(() => {
    if (!selected) return setDetail(null);
    let live = true;
    api
      .runbook(selected)
      .then((d) => live && setDetail(d))
      .catch((e) => live && setError(e instanceof Error ? e.message : String(e)));
    return () => {
      live = false;
    };
  }, [selected]);

  const upload = async (files: FileList | null) => {
    if (!files?.length) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.uploadRunbooks(Array.from(files));
      const flagged = res.reduce((n, r) => n + r.flagged_sections.length, 0);
      setNotice(
        `Uploaded ${res.length} runbook${res.length === 1 ? "" : "s"} as untrusted` +
          (flagged ? ` · ${flagged} section${flagged === 1 ? "" : "s"} flagged as possible prompt injection` : ""),
      );
      if (res[0]) setSelected(res[0].id);
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  const remove = async (id: string) => {
    if (!window.confirm(`Delete uploaded runbook "${id}"?`)) return;
    try {
      await api.deleteRunbook(id);
      setNotice(`Deleted ${id}`);
      setSelected(null);
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const bundled = (list ?? []).filter((r) => r.trust === "bundled");
  const uploaded = (list ?? []).filter((r) => r.trust === "uploaded");

  const Item = ({ r }: { r: RunbookSummary }) => (
    <li>
      <button
        onClick={() => setSelected(r.id)}
        aria-current={selected === r.id}
        data-testid={`runbook-${r.id}`}
        className={cn(
          "block w-full border-l-2 px-3 py-2 text-left",
          selected === r.id ? "border-red-ink bg-paper" : "border-transparent hover:bg-paper",
        )}
      >
        <div className="truncate text-sm text-ink">{r.title}</div>
        <div className="text-[11px] text-dim">
          {r.sections.length} sections · {r.commands} commands
          {r.flagged_sections.length ? <span className="text-red-ink"> · {r.flagged_sections.length} flagged</span> : null}
        </div>
      </button>
    </li>
  );

  return (
    <main className="mx-auto grid max-w-[1600px] grid-cols-[minmax(0,1fr)] gap-5 px-4 py-6 sm:px-5 lg:grid-cols-[340px_minmax(0,1fr)]">
      <aside className="min-w-0 space-y-5">
        <header>
          <h1 className="font-display text-3xl leading-tight text-ink">Runbooks</h1>
          <p className="mt-1 text-sm text-dim">
            The knowledge base remediation steps are cited from. Commands are only ever copied verbatim from these documents.
          </p>
        </header>
        <Card>
          <CardHeader>
            <CardTitle code="A">Upload</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            <input ref={fileRef} type="file" accept=".md,.markdown" multiple className="sr-only" id="rb-upload" data-testid="runbook-upload" onChange={(e) => upload(e.target.files)} />
            <Button size="sm" variant="outline" disabled={busy} onClick={() => fileRef.current?.click()}>
              <Upload className="h-3 w-3" /> Add Markdown runbooks
            </Button>
            <p className="text-xs text-dim">Uploads are private to this session, marked untrusted, and their commands always require approval.</p>
            {notice && (
              <p className="text-xs text-ink" data-testid="runbook-notice">
                {notice}
              </p>
            )}
            {error && <p className="border border-red-ink p-2 text-xs text-red-ink">{error}</p>}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle code="B">Library</CardTitle>
            <span className="text-[11px] text-dim">{list ? `${list.length} total` : "…"}</span>
          </CardHeader>
          <div className="py-2" data-testid="runbook-list">
            {uploaded.length > 0 && (
              <>
                <div className="label px-3 pb-1 pt-1 text-dim">Your uploads</div>
                <ul>
                  {uploaded.map((r) => (
                    <Item key={r.id} r={r} />
                  ))}
                </ul>
              </>
            )}
            <div className="label px-3 pb-1 pt-2 text-dim">Bundled</div>
            <ul>
              {bundled.map((r) => (
                <Item key={r.id} r={r} />
              ))}
            </ul>
          </div>
        </Card>
      </aside>

      <section className="min-w-0">
        {!detail ? (
          <Card>
            <CardContent className="text-sm text-dim">{list ? "Select a runbook." : "Loading…"}</CardContent>
          </Card>
        ) : (
          <Card data-testid="runbook-detail">
            <CardHeader>
              <div className="min-w-0">
                <h2 className="truncate font-display text-2xl leading-tight text-ink">{detail.title}</h2>
                <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-dim">
                  <Badge tone={detail.trust === "bundled" ? "outline" : "amberline"}>{detail.trust === "bundled" ? "Bundled" : "Uploaded · untrusted"}</Badge>
                  <span className="font-mono">{detail.doc}</span>
                  {detail.tags.map((t) => (
                    <Badge key={t} tone="neutral">
                      {t}
                    </Badge>
                  ))}
                </div>
              </div>
              {detail.trust === "uploaded" && (
                <Button size="sm" variant="outline" onClick={() => remove(detail.id)} data-testid="runbook-delete">
                  <Trash2 className="h-3 w-3" /> Delete
                </Button>
              )}
            </CardHeader>
            <CardContent className="space-y-4">
              {detail.chunks.map((c) => (
                <article key={c.id} className={cn("border p-3", c.flagged.length ? "border-red-ink" : "border-rule")} data-testid="runbook-chunk">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="text-xs font-medium text-ink">{c.section_path}</div>
                    <div className="font-mono text-[11px] text-dim">
                      {c.id} · L{c.line_start}–{c.line_end}
                    </div>
                  </div>
                  {c.flagged.length > 0 && (
                    <p className="mt-2 flex items-center gap-1 text-xs text-red-ink" data-testid="runbook-flagged">
                      <ShieldAlert className="h-3 w-3" /> Flagged as possible prompt injection ({c.flagged.join(", ")}): quarantined, never used as a remediation source.
                    </p>
                  )}
                  <pre className="mt-2 max-h-80 overflow-auto whitespace-pre-wrap break-words bg-paper p-2 font-mono text-xs text-ink">{c.text}</pre>
                  {c.commands.length > 0 && (
                    <div className="mt-2 text-[11px] text-dim">
                      Catalogued commands: {c.commands.map((x) => x.id).join(", ")}
                    </div>
                  )}
                </article>
              ))}
            </CardContent>
          </Card>
        )}
      </section>
    </main>
  );
}
