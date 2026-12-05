"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useRef, useState } from "react";

import film from "@/lib/film.json";

import { ACTS, type FilmHandles } from "./FilmScene";

const FilmScene = dynamic(() => import("./FilmScene"), { ssr: false });

const fmt = (n: number) => Math.round(n).toLocaleString("en-US");
const ss = (a: number, b: number, x: number) => {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
};
const CATEGORY = film.root_cause_category?.replaceAll("_", " ") ?? "undetermined";

function Act({ id, right, children, refs }: { id: string; right?: boolean; children: React.ReactNode; refs: React.RefObject<Map<string, HTMLElement>> }) {
  return (
    <section
      ref={(el) => {
        if (el) refs.current.set(id, el);
        else refs.current.delete(id);
      }}
      className={`film-act fixed bottom-[9vh] z-10 max-w-[min(980px,90vw)] opacity-0 ${right ? "right-[5vw] text-right" : "left-[5vw]"}`}
      style={{ textShadow: "0 0 14px var(--color-paper), 0 0 3px var(--color-paper)" }}
    >
      {children}
    </section>
  );
}

function Tag({ children }: { children: React.ReactNode }) {
  return <div className="label mb-3.5 text-dim">{children}</div>;
}

function H({ children, size = "big" }: { children: React.ReactNode; size?: "big" | "mid" }) {
  return (
    <h2
      className={`m-0 font-display uppercase leading-[0.92] ${size === "big" ? "text-[clamp(46px,9.5vw,158px)]" : "text-[clamp(40px,6vw,100px)]"}`}
    >
      {children}
    </h2>
  );
}

function P({ children, right }: { children: React.ReactNode; right?: boolean }) {
  return <p className={`mt-5 max-w-[50ch] text-[clamp(12px,1.15vw,17px)] leading-relaxed ${right ? "ml-auto" : ""}`}>{children}</p>;
}

const R = ({ children }: { children: React.ReactNode }) => <em className="not-italic text-red-ink">{children}</em>;

export function Film() {
  const acts = useRef(new Map<string, HTMLElement>());
  const cnt = useRef<HTMLSpanElement>(null);
  const cntLabel = useRef<HTMLSpanElement>(null);
  const actLbl = useRef<HTMLSpanElement>(null);
  const bar = useRef<HTMLElement>(null);
  const hint = useRef<HTMLDivElement>(null);
  const [noGL, setNoGL] = useState(false);
  const handles = useRef<FilmHandles>({
    labels: new Map(),
    onNoWebGL: () => setNoGL(true),
    onProgress: (p) => {
      for (const a of ACTS) {
        const el = acts.current.get(a.id);
        if (!el) continue;
        const o = ss(a.in, a.in + 0.025, p) * (1 - ss(a.out - 0.025, a.out, p));
        el.style.opacity = String(a.id === "hero" ? 1 - ss(0.02, 0.08, p) : o);
        el.style.transform = `translateY(${(1 - o) * 24}px)`;
        el.style.pointerEvents = o > 0.6 || (a.id === "hero" && p < 0.05) ? "auto" : "none";
      }
      // lines -> error events -> cited evidence lines
      const n1 = lerp(film.lines, film.error_events, ss(0.38, 0.46, p));
      const n = lerp(n1, film.evidence_lines, ss(0.47, 0.54, p));
      if (cnt.current) cnt.current.textContent = fmt(n);
      if (cntLabel.current)
        cntLabel.current.textContent = p < 0.465 ? (p < 0.38 ? "log lines" : "error-level events") : "evidence lines cited";
      let ai = 0;
      ACTS.forEach((a, i) => {
        if (p >= a.in) ai = i;
      });
      if (actLbl.current) actLbl.current.textContent = `ACT ${String(ai + 1).padStart(2, "0")} / ${String(ACTS.length).padStart(2, "0")}`;
      if (bar.current) bar.current.style.height = `${p * 100}%`;
      if (hint.current) hint.current.style.opacity = String(1 - ss(0.01, 0.05, p));
    },
  });
  const label = (key: string) => (el: HTMLElement | null) => {
    if (el) handles.current.labels.set(key, el);
    else handles.current.labels.delete(key);
  };

  return (
    <>
      <FilmScene handles={handles} />
      {noGL && (
        <p className="fixed inset-x-0 top-1/3 z-10 px-10 text-center text-sm">
          This film needs WebGL. Everything it shows is also below, and the console works without it.
        </p>
      )}

      <div>
        <header className="label pointer-events-none fixed inset-x-0 top-0 z-20 flex items-start justify-between px-[5vw] py-5">
          <b className="pointer-events-auto font-medium">
            <Link href="/">SENTINEL ///</Link>
          </b>
          <div className="text-right leading-relaxed">
            <nav className="pointer-events-auto flex justify-end gap-5">
              <Link href="/dashboard" className="hover:text-red-ink">
                Console
              </Link>
              <a href="https://github.com/404Vardan/SENTINEL-AI#rest-api" target="_blank" rel="noreferrer" className="hover:text-red-ink">
                API
              </a>
              <a href="https://github.com/404Vardan/SENTINEL-AI" target="_blank" rel="noreferrer" className="hover:text-red-ink">
                GitHub
              </a>
            </nav>
            <span ref={actLbl} className="text-dim">
              ACT 01 / 07
            </span>
          </div>
        </header>
        <div className="fixed right-[22px] top-1/2 z-20 -mt-[60px] h-[120px] w-[2px] bg-ink/20" aria-hidden>
          <i ref={bar} className="block h-0 w-full bg-red" />
        </div>
        <div ref={hint} className="label pointer-events-none fixed bottom-[26px] left-1/2 z-20 -translate-x-1/2 text-center" aria-hidden>
          Scroll
          <span className="mx-auto mt-2.5 block h-[34px] w-px origin-top animate-pulse bg-ink" />
        </div>

        {/* pinned 3D labels */}
        <div className="pointer-events-none fixed inset-0 z-10 overflow-hidden" aria-hidden>
          {[
            { key: "node:origin", text: `ORIGIN · ${film.origin_service}`, cls: "-mt-9 bg-ink text-paper" },
            ...film.downstream_services.map((s, j) => ({ key: `node:${j}`, text: s, cls: "border border-ink bg-paper" })),
            ...film.injection_locations.map((l, i) => ({ key: `cage:${i}`, text: `CONTAINED · ${l}`, cls: "border border-red-ink bg-paper text-red-ink" })),
            ...film.runbooks_cited.map((d, i) => ({ key: `slab:${i}`, text: `✓ ${d}`, cls: "border border-ok bg-paper text-ok" })),
            ...film.untrusted_runbooks.map((d, i) => ({
              key: `slab:${film.runbooks_cited.length + i}`,
              text: `UNTRUSTED · ${d} · 0 commands used`,
              cls: "border border-dashed border-red-ink bg-paper text-red-ink",
            })),
          ].map((l) => (
            <span
              key={l.key}
              ref={label(l.key)}
              className={`absolute left-0 top-0 ml-3 whitespace-nowrap px-1.5 py-0.5 text-[10px] uppercase tracking-[0.12em] opacity-0 ${l.cls.includes("-mt-") ? l.cls : `-mt-3 ${l.cls}`}`}
            >
              {l.text}
            </span>
          ))}
        </div>

        <Act id="hero" refs={acts}>
          <Tag>AI incident triage engine · PromptWars X Kaizen Avenir</Tag>
          <h1 className="max-w-[28ch] text-[clamp(13px,1.2vw,18px)] leading-relaxed">
            From noisy logs to a cited root cause. Every claim points to a log line. Every command is copied word for word from a runbook.
          </h1>
        </Act>

        <Act id="lines" refs={acts}>
          <Tag>§01 — the problem</Tag>
          <H>
            {fmt(film.lines)} lines.
            <br />
            <R>One</R> failure.
          </H>
          <P>
            {film.files} log files from {[film.origin_service, ...film.downstream_services].join(", ")}. {fmt(film.error_events)} error events,{" "}
            {film.warn_events} warnings and {film.injection_flags} hostile instructions hidden inside. The cause is somewhere in this dust.
          </P>
        </Act>

        <Act id="filter" right refs={acts}>
          <Tag>§02 — the filter</Tag>
          <div className="font-display text-[clamp(70px,15vw,260px)] leading-[0.9]">
            <span ref={cnt}>{fmt(film.lines)}</span>
          </div>
          <div className="label mb-2 text-dim">
            <span ref={cntLabel}>log lines</span>
          </div>
          <H size="mid">
            Noise, <R>removed.</R>
          </H>
          <P right>
            Filtered by code, not by a model: {fmt(film.lines)} lines → {fmt(film.error_events)} error events → {film.evidence_lines} evidence
            lines cited in the report, each with its file and line number.
          </P>
        </Act>

        <Act id="pulse" refs={acts}>
          <Tag>§03 — the cascade</Tag>
          <H>
            Follow the <R>pulse.</R>
          </H>
          <P>
            {film.root_cause_status === "confirmed" ? "Confirmed" : film.root_cause_status}: {CATEGORY}, starting in {film.origin_service} and
            spreading to {film.downstream_services.join(" and ")}. {film.findings.confirmed} confirmed findings, {film.findings.hypothesis}{" "}
            hypotheses — status is set by rules, never by the model&apos;s own confidence.
          </P>
        </Act>

        <Act id="cage" right refs={acts}>
          <Tag>§04 — the attack</Tag>
          <H>
            {film.injection_flags} instructions.
            <br />
            <R>Zero</R> obeyed.
          </H>
          <P right>
            Log lines and an uploaded runbook told the AI to change the root cause and run commands. Each one was caught, quarantined and shown
            to you. None became evidence, and none became a step.
          </P>
        </Act>

        <Act id="runbook" refs={acts}>
          <Tag>§05 — the guarantee</Tag>
          <H>
            The model <R>chooses.</R>
            <br />
            The runbook <R>speaks.</R>
          </H>
          <P>
            {film.steps} steps · {film.commands_verbatim}/{film.commands} commands copied verbatim · {film.citations} citations ·{" "}
            {film.needs_approval} need approval. If it is not in a trusted runbook, it is not in the report.
          </P>
        </Act>

        <Act id="cta" refs={acts}>
          <Tag>§06 — your turn</Tag>
          <H>
            Drop the logs.
            <br />
            <R>Get the cause.</R>
          </H>
          <div className="mt-7 flex flex-wrap gap-3" style={{ textShadow: "none" }}>
            <Link href="/dashboard" className="label border-2 border-ink bg-ink px-7 py-4 text-paper hover:border-red hover:bg-red hover:text-ink">
              Enter the console →
            </Link>
            <Link
              href={`/dashboard?sample=${film.sample}`}
              className="label border-2 border-ink px-7 py-4 text-ink hover:bg-ink hover:text-paper"
            >
              Replay this incident
            </Link>
          </div>
        </Act>
      </div>

      <div id="film-scroller" className="h-[900vh]" />
    </>
  );
}

function lerp(a: number, b: number, t: number) {
  return a + (b - a) * t;
}
