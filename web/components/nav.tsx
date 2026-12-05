import Link from "next/link";

export function Nav() {
  return (
    <header className="sticky top-0 z-40 border-b border-ink bg-paper">
      <nav className="mx-auto flex h-12 max-w-[1600px] items-center justify-between px-5">
        <Link href="/" className="label font-medium text-ink">
          SENTINEL <span className="text-red-ink">///</span>
        </Link>
        <div className="flex items-center gap-6">
          <Link href="/dashboard" className="label text-dim hover:text-ink">
            Console
          </Link>
          <a href="https://github.com/404Vardan/SENTINEL-AI#rest-api" className="label text-dim hover:text-ink" rel="noreferrer" target="_blank">
            API
          </a>
          <a href="https://github.com/404Vardan/SENTINEL-AI" className="label text-dim hover:text-ink" rel="noreferrer" target="_blank">
            GitHub
          </a>
        </div>
      </nav>
    </header>
  );
}
