import Link from "next/link";
import { ShieldCheck } from "lucide-react";

export function Nav() {
  return (
    <header className="sticky top-0 z-40 border-b border-ink-800/80 bg-ink-950/70 backdrop-blur-xl">
      <nav className="mx-auto flex h-14 max-w-7xl items-center justify-between px-5">
        <Link href="/" className="flex items-center gap-2 font-semibold tracking-tight">
          <ShieldCheck className="h-5 w-5 text-cyan-glow" aria-hidden />
          <span>
            SENTINEL <span className="text-cyan-glow">AI</span>
          </span>
        </Link>
        <div className="flex items-center gap-1 text-sm">
          <Link href="/dashboard" className="rounded-md px-3 py-1.5 text-ink-300 hover:bg-ink-800 hover:text-ink-100">
            Dashboard
          </Link>
          <a href="/api-docs" className="rounded-md px-3 py-1.5 text-ink-300 hover:bg-ink-800 hover:text-ink-100">
            API
          </a>
          <a
            href="https://github.com/404Vardan/SENTINEL-AI"
            className="rounded-md px-3 py-1.5 text-ink-300 hover:bg-ink-800 hover:text-ink-100"
            rel="noreferrer"
            target="_blank"
          >
            GitHub
          </a>
        </div>
      </nav>
    </header>
  );
}
