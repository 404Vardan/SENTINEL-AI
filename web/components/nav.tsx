import Link from "next/link";

const LINKS: [string, string][] = [
  ["/dashboard", "Console"],
  ["/samples", "Samples"],
  ["/incidents", "Incidents"],
  ["/compare", "Compare"],
  ["/runbooks", "Runbooks"],
  ["/scanner", "Scanner"],
  ["/evaluation", "Evaluation"],
  ["/how-it-works", "How it works"],
  ["/api-reference", "API"],
];

export function Nav() {
  return (
    <header className="sticky top-0 z-40 border-b border-ink bg-paper">
      <nav className="mx-auto flex h-12 max-w-[1600px] items-center justify-between px-5">
        <Link href="/" className="label shrink-0 font-medium text-ink">
          SENTINEL <span className="text-red-ink">///</span>
        </Link>
        <div className="ml-4 flex min-w-0 items-center gap-4 overflow-x-auto lg:gap-5">
          {LINKS.map(([href, label]) => (
            <Link key={href} href={href} className="label shrink-0 whitespace-nowrap text-dim hover:text-ink">
              {label}
            </Link>
          ))}
          <a href="https://github.com/404Vardan/SENTINEL-AI" className="label hidden text-dim hover:text-ink md:inline" rel="noreferrer" target="_blank">
            GitHub
          </a>
        </div>
      </nav>
    </header>
  );
}
